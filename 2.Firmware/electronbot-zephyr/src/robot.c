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
 */
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>

#include "joints.h"
#include "robot.h"
#include "servo_bus.h"

LOG_MODULE_REGISTER(eb_robot, CONFIG_EB_LOG_LEVEL);

static void update_joint(struct eb_robot *r, int j, float model)
{
	const struct eb_joint *joint = &eb_joints[j];
	float servo = eb_joint_model_to_servo(joint, model);

	if (eb_joint_servo_in_range(joint, servo)) {
		float reply;

		if (eb_servo_command(joint->i2c_addr, EB_SERVO_OP_SET_ANGLE,
				     servo, &reply) == 0) {
			r->servo_angle[j] = reply;
			r->online[j] = true;
		} else {
			r->online[j] = false;
			r->bus_errors++;
		}
	}
	r->angle[j] = eb_joint_servo_to_model(joint, r->servo_angle[j]);
}

void eb_robot_init(struct eb_robot *r)
{
	memset(r, 0, sizeof(*r));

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

	if (r->enabled != (data.enable != 0)) {
		r->enabled = data.enable != 0;
		for (int j = 0; j < EB_JOINT_COUNT; j++) {
			if (eb_servo_enable(eb_joints[j].i2c_addr, r->enabled) != 0) {
				r->online[j] = false;
				r->bus_errors++;
			}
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

void eb_robot_status(const struct eb_robot *r, uint8_t out[EB_STATUS_BYTES])
{
	memset(out, 0, EB_STATUS_BYTES);
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		eb_put_le_float(out + EB_EXTRA_JOINTS_OFF + 4 * j, r->angle[j]);
	}
}
