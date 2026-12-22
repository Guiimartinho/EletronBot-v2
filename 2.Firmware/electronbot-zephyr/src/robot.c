/*
 * Joint handling, from the original firmware.
 *
 * Two deliberate differences, both only in the telemetry:
 *  - When a set-point maps outside the servo range, the original skips the
 *    command (kept here) but then converts the stored model angle again as
 *    if it were a servo angle, so the angle it reports is wrong. Here the
 *    last angle the servo reported is kept and converted once.
 *  - After switching the motors on or off, the original stores the servo's
 *    answer as the joint angle; that answer holds stale bytes (the servo
 *    does not refresh it for this opcode). Here it is ignored.
 *
 * With CONFIG_EB_SAFETY, the set-points go through motion.c on their way to
 * the servos, the motors start from where the joints are, and the robot goes
 * to rest when the host is gone.
 */
#include <math.h>
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>

#include "joints.h"
#include "motion.h"
#include "robot.h"
#include "sensors.h"
#include "servo_bus.h"

LOG_MODULE_REGISTER(eb_robot, CONFIG_EB_LOG_LEVEL);

/* Send a servo its angle and take what it reports. */
static bool command_servo(struct eb_robot *r, int j, float servo)
{
	float reply;

	if (r->enabled && fabsf(servo - r->told[j]) > 0.1f) {
		eb_sensors_moved(j != 0);       /* any but the head's */
	}
	r->told[j] = servo;
	if (eb_servo_command(eb_joints[j].i2c_addr, EB_SERVO_OP_SET_ANGLE, servo, &reply) == 0) {
		r->servo_angle[j] = reply;
		r->online[j] = true;
	} else {
		r->online[j] = false;
		r->bus_errors++;
	}
	return r->online[j];
}

static void send_enable(struct eb_robot *r, int j, bool on)
{
	if (eb_servo_enable(eb_joints[j].i2c_addr, on) != 0) {
		r->online[j] = false;
		r->bus_errors++;
	}
}

void eb_robot_status(const struct eb_robot *r, uint8_t out[EB_STATUS_BYTES])
{
	memset(out, 0, EB_STATUS_BYTES);
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		eb_put_le_float(out + EB_EXTRA_JOINTS_OFF + 4 * j, r->angle[j]);
		if (!r->online[j]) {
			out[EB_STATUS_MISSING_OFF] |= BIT(j);
		}
	}
	out[EB_EXTRA_MARK_OFF] = EB_EXTRA_MARK;
#ifdef CONFIG_EB_SAFETY
	out[EB_STATUS_FLAGS_OFF] = r->motion.blocked | (r->parked ? EB_STATUS_PARKED : 0);
#endif
}

static void hear_host(struct eb_robot *r, const uint8_t extra[EB_EXTRA_BYTES])
{
	r->heard = k_uptime_get();
	r->alone = false;
	r->hold_ms = extra[EB_EXTRA_MARK_OFF] == EB_EXTRA_MARK ?
		     extra[EB_EXTRA_HOLD_OFF] * 100U : CONFIG_EB_HOLD_MS;
}

void eb_robot_host_waits(struct eb_robot *r)
{
	if (!r->alone) {
		r->heard = k_uptime_get();
	}
}

/* How long the host may still be quiet. */
static int64_t wait_for_host(struct eb_robot *r)
{
	int64_t left = r->heard + r->hold_ms - k_uptime_get();

	if (r->alone || r->hold_ms == 0) {
		return INT32_MAX;
	}
	if (left <= 0) {
		eb_robot_host_gone(r);
		return INT32_MAX;
	}
	return left;
}

#ifdef CONFIG_EB_SAFETY

/* Where parking takes the joints, and the longest it may take. */
static const float rest[EB_JOINT_COUNT];
#define PARKING_MS 3000

/* Ask a servo where its joint is, and take the movement from there. */
static void find_joint(struct eb_robot *r, int j)
{
	const struct eb_joint *joint = &eb_joints[j];
	float reply;

	r->online[j] = eb_servo_command(joint->i2c_addr, EB_SERVO_OP_GET_ANGLE, 0.0f, &reply) == 0;
	if (r->online[j] && isfinite(reply)) {
		r->servo_angle[j] = reply;
	}
	r->angle[j] = eb_joint_servo_to_model(joint, r->servo_angle[j]);
	eb_motion_place(&r->motion, j, r->angle[j]);
}

static float servo_for(int j, float model)
{
	const struct eb_joint *joint = &eb_joints[j];

	return CLAMP(eb_joint_model_to_servo(joint, model), joint->servo_min, joint->servo_max);
}

/* The motors come on with each servo told to stay where it is, so nothing
 * jumps; from there the joints go to the host's set-points. */
static void switch_motors(struct eb_robot *r, bool on)
{
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		if (on) {
			find_joint(r, j);
			(void)command_servo(r, j, servo_for(j, r->motion.at[j]));
		}
		send_enable(r, j, on);
	}
	r->enabled = on;
	r->moving = on;
	r->updated = k_uptime_get();
	LOG_INF("motors %s", on ? "on" : "off");
}

void eb_robot_init(struct eb_robot *r)
{
	memset(r, 0, sizeof(*r));
	r->alone = true;
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		/* Until a servo answers, report the neutral position. */
		r->servo_angle[j] = eb_joint_model_to_servo(&eb_joints[j], 0.0f);
		/* If the head restarted alone, the servos are still holding. */
		send_enable(r, j, false);
		find_joint(r, j);
	}
}

void eb_robot_apply_extra(struct eb_robot *r, const uint8_t extra[EB_EXTRA_BYTES])
{
	struct eb_extra_data data;
	bool on;

	eb_extra_decode(extra, &data);
	on = data.enable != 0;
	hear_host(r, extra);
	r->parking = false;
	r->parked = false;
	if (r->enabled != on) {
		switch_motors(r, on);
	}
	/* One out of its joint's range is ignored, as the original does. */
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		const struct eb_joint *joint = &eb_joints[j];

		if (eb_joint_servo_in_range(joint, eb_joint_model_to_servo(joint, data.joints[j]))) {
			r->setpoint[j] = data.joints[j];
		}
	}
}

void eb_robot_update_joints(struct eb_robot *r)
{
	const float *goal = r->parking ? rest : r->setpoint;
	int64_t now = k_uptime_get();
	uint32_t ms = (uint32_t)MIN(now - r->updated, 100);

	r->updated = now;
	if (r->enabled) {
		r->moving = eb_motion_step(&r->motion, goal, ms);
	}
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		const struct eb_joint *joint = &eb_joints[j];
		float told = servo_for(j, r->motion.at[j]);

		if (!command_servo(r, j, told)) {
			continue;
		}
		r->angle[j] = eb_joint_servo_to_model(joint, r->servo_angle[j]);
		if (!r->enabled) {
			/* Nobody holds it: it is where a hand left it. */
			eb_motion_place(&r->motion, j, r->angle[j]);
			continue;
		}
		if (eb_motion_measured(&r->motion, j, goal[j], told - r->servo_angle[j],
				       r->angle[j], ms)) {
			LOG_WRN("%s: blocked at %d degrees", joint->name, (int)r->angle[j]);
		}
	}
}

void eb_robot_host_gone(struct eb_robot *r)
{
	r->alone = true;
	if (r->enabled && !r->parking) {
		LOG_INF("no host: going to rest");
		r->parking = true;
		r->moving = true;
		r->heard = k_uptime_get();
	}
}

uint32_t eb_robot_tick(struct eb_robot *r)
{
	int64_t next = wait_for_host(r);
	int64_t now = k_uptime_get();

	if (!r->enabled) {
		return (uint32_t)next;
	}
	if (r->moving) {
		if (now - r->updated >= CONFIG_EB_MOTION_PERIOD_MS) {
			eb_robot_update_joints(r);
			now = k_uptime_get();
		}
		next = MIN(next, MAX(r->updated + CONFIG_EB_MOTION_PERIOD_MS - now, 1));
	}
	/* There, or something is in the way: let go. */
	if (r->parking && (!r->moving || now - r->heard >= PARKING_MS)) {
		switch_motors(r, false);
		r->parking = false;
		r->parked = true;
		next = INT32_MAX;
	}
	return (uint32_t)next;
}

#else /* As the original: the set-points go straight to the servos. */

static void update_joint(struct eb_robot *r, int j, float model)
{
	const struct eb_joint *joint = &eb_joints[j];
	float servo = eb_joint_model_to_servo(joint, model);

	if (eb_joint_servo_in_range(joint, servo)) {
		(void)command_servo(r, j, servo);
	}
	r->angle[j] = eb_joint_servo_to_model(joint, r->servo_angle[j]);
}

void eb_robot_init(struct eb_robot *r)
{
	memset(r, 0, sizeof(*r));
	r->alone = true;
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		/* Until a servo answers, report the neutral position. */
		r->servo_angle[j] = eb_joint_model_to_servo(&eb_joints[j], 0.0f);
		update_joint(r, j, 0.0f);
	}
}

void eb_robot_apply_extra(struct eb_robot *r, const uint8_t extra[EB_EXTRA_BYTES])
{
	struct eb_extra_data data;

	eb_extra_decode(extra, &data);
	hear_host(r, extra);
	if (r->enabled != (data.enable != 0)) {
		r->enabled = data.enable != 0;
		for (int j = 0; j < EB_JOINT_COUNT; j++) {
			send_enable(r, j, r->enabled);
		}
		LOG_INF("motors %s", r->enabled ? "on" : "off");
	}

	memcpy(r->setpoint, data.joints, sizeof(r->setpoint));
}

void eb_robot_update_joints(struct eb_robot *r)
{
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		update_joint(r, j, r->setpoint[j]);
	}
}

void eb_robot_host_gone(struct eb_robot *r)
{
	r->alone = true;
}

uint32_t eb_robot_tick(struct eb_robot *r)
{
	return (uint32_t)wait_for_host(r);
}

#endif /* CONFIG_EB_SAFETY */
