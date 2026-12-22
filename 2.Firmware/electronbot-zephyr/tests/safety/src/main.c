/*
 * What protects the robot, on native_sim: the rules on their own (motion.c), then the
 * firmware's joint code (robot.c) with six emulated ServoDrive boards that can be anywhere,
 * get stuck, or be missing. The time is simulated, so waiting costs nothing.
 */
#include <math.h>
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/random/random.h>
#include <zephyr/ztest.h>

#include "joints.h"
#include "motion.h"
#include "protocol.h"
#include "robot.h"
#include "servo_bus.h"

#include "servo_emul.h"

enum { HEAD, LEFT_ROLL, LEFT_PITCH, RIGHT_ROLL, RIGHT_PITCH, BODY };

static const float zero[EB_JOINT_COUNT];
static struct eb_robot robot;

static struct servo_emul_state *servo(int j)
{
	return servo_emul(eb_joints[j].i2c_addr);
}

/* Where the emulated servo has the joint, as a model angle. */
static float is_at(int j)
{
	return eb_joint_servo_to_model(&eb_joints[j], servo(j)->angle);
}

static void put(int j, float model)
{
	servo(j)->angle = eb_joint_model_to_servo(&eb_joints[j], model);
}

static float between(float low, float high)
{
	return low + (high - low) * (sys_rand32_get() / 4294967296.0f);
}

/* ------------------------------------------------------------ the rules */

ZTEST(rules, test_a_raised_arm_is_open)
{
	/* The Studio's numbers (3.Software/studio/ebstudio/joints.py). */
	zassert_equal(eb_arm_min_roll(0.0f), 0.0f);
	zassert_equal(eb_arm_min_roll(125.0f), 0.0f);
	zassert_within(eb_arm_min_roll(130.0f), 7.5f, 1e-4f);
	zassert_equal(eb_arm_min_roll(135.0f), 15.0f);
	zassert_equal(eb_arm_min_roll(180.0f), 15.0f);
	zassert_equal(eb_arm_max_pitch(15.0f), 180.0f);
	zassert_equal(eb_arm_max_pitch(0.0f), 125.0f);
	for (float roll = 0.0f; roll < 15.0f; roll += 0.5f) {
		zassert_within(eb_arm_min_roll(eb_arm_max_pitch(roll)), roll, 1e-3f);
	}
}

/* Whatever the host asks for, the joints stay in range and under their speeds, and a
 * raised arm open. */
ZTEST(rules, test_any_set_point_is_safe)
{
	struct eb_motion m = { 0 };
	float goal[EB_JOINT_COUNT] = { 0 };
	float before[EB_JOINT_COUNT];

	for (int step = 0; step < 50000; step++) {
		uint32_t ms = 1 + sys_rand32_get() % 100;

		if (sys_rand32_get() % 12 == 0) {
			for (int j = 0; j < EB_JOINT_COUNT; j++) {
				goal[j] = between(eb_joints[j].model_min, eb_joints[j].model_max);
			}
		}
		memcpy(before, m.at, sizeof(before));
		(void)eb_motion_step(&m, goal, ms);
		for (int j = 0; j < EB_JOINT_COUNT; j++) {
			const struct eb_joint *joint = &eb_joints[j];

			zassert_true(m.at[j] >= joint->model_min && m.at[j] <= joint->model_max);
			if (j != LEFT_ROLL && j != RIGHT_ROLL) {
				zassert_true(fabsf(m.at[j] - before[j]) <=
					     joint->speed * ms / 1000.0f + 1e-3f, "%s", joint->name);
			}
		}
		zassert_true(m.at[LEFT_ROLL] >= eb_arm_min_roll(m.at[LEFT_PITCH]) - 1e-3f);
		zassert_true(m.at[RIGHT_ROLL] >= eb_arm_min_roll(m.at[RIGHT_PITCH]) - 1e-3f);
	}
}

ZTEST(rules, test_it_arrives)
{
	static const float up[EB_JOINT_COUNT] = { -15.0f, 0.0f, 180.0f, 30.0f, 180.0f, 90.0f };
	struct eb_motion m = { 0 };
	int steps = 0;

	while (eb_motion_step(&m, up, 20)) {
		zassert_true(++steps < 60, "still moving after 1.2 s");
	}
	zassert_true(steps > 10, "a jump");
	zassert_equal(m.at[LEFT_PITCH], 180.0f);
	zassert_equal(m.at[LEFT_ROLL], 15.0f, "up there, not closed");
	zassert_equal(m.at[BODY], 90.0f);
	steps = 0;
	while (eb_motion_step(&m, zero, 20)) {
		zassert_true(++steps < 60);
	}
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		zassert_within(m.at[j], 0.0f, 0.02f);
	}
}

ZTEST_SUITE(rules, NULL, NULL, NULL, NULL, NULL);

/* ------------------------------------------------------------ the robot */

/* What the host sends with a chunk. `hold` in tenths of a second; negative: as the original
 * SDK, which knows nothing of it. */
static void host(bool on, const float model[EB_JOINT_COUNT], int hold)
{
	struct eb_extra_data data = { .enable = on };
	uint8_t extra[EB_EXTRA_BYTES] = { 0 };

	memcpy(data.joints, model, sizeof(data.joints));
	eb_extra_encode(&data, extra);
	if (hold >= 0) {
		extra[EB_EXTRA_MARK_OFF] = EB_EXTRA_MARK;
		extra[EB_EXTRA_HOLD_OFF] = hold;
	}
	eb_robot_apply_extra(&robot, extra);
}

/* `ms` of the stream loop with a host that sends 30 frames a second. */
static void frames(bool on, const float model[EB_JOINT_COUNT], int ms)
{
	for (int64_t end = k_uptime_get() + ms; k_uptime_get() < end;) {
		host(on, model, 10);
		eb_robot_update_joints(&robot);
		(void)eb_robot_tick(&robot);
		k_msleep(33);
	}
}

/* `ms` of the stream loop with nothing coming from the host. */
static void silence(int ms)
{
	for (int64_t end = k_uptime_get() + ms; k_uptime_get() < end;) {
		uint32_t wait = eb_robot_tick(&robot);

		zassert_true(wait >= 1, "a loop that never sleeps");
		k_msleep(MIN(wait, 100));
	}
}

static uint8_t flags(void)
{
	uint8_t status[EB_STATUS_BYTES];

	eb_robot_status(&robot, status);
	zassert_equal(status[0], 0);
	zassert_equal(status[EB_EXTRA_MARK_OFF], EB_EXTRA_MARK);
	return status[EB_STATUS_FLAGS_OFF];
}

static void before_each(void *fixture)
{
	ARG_UNUSED(fixture);
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		struct servo_emul_state *s = servo(j);

		s->offline = s->stuck = s->enabled = false;
		put(j, 0.0f);
		s->setpoint = s->angle;
	}
	zassert_ok(eb_servo_bus_init());
	eb_robot_init(&robot);
	servo_emul_reset_counters();
}

/* The head restarted alone: the motors were on, holding a pose. */
ZTEST(robot, test_the_motors_are_off_after_a_restart)
{
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		servo(j)->enabled = true;
	}
	put(BODY, 45.0f);
	servo(BODY)->setpoint = servo(BODY)->angle;
	eb_robot_init(&robot);
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		zassert_false(servo(j)->enabled);
	}
	zassert_within(robot.angle[BODY], 45.0f, 0.01f, "it knows where the joint is");
	zassert_within(is_at(BODY), 45.0f, 0.01f, "and did not move it");
}

/* The motors come on with the joints where they were left, and take them from there at
 * their speed. The original jumps: 70 degrees at once, here. */
ZTEST(robot, test_nothing_jumps_when_the_motors_come_on)
{
	static const float goal[EB_JOINT_COUNT] = { 10.0f, 20.0f, 100.0f, 5.0f, 60.0f, -30.0f };

	put(BODY, 40.0f);
	put(LEFT_PITCH, 150.0f);
	put(LEFT_ROLL, 25.0f);
	servo(BODY)->setpoint = 0.0f;           /* an old set-point, far away */
	servo_emul_reset_counters();
	frames(true, goal, 1000);
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		const struct eb_joint *joint = &eb_joints[j];
		float per_degree = (joint->servo_max - joint->servo_min) / (joint->model_max - joint->model_min);
		/* The longest step: 40 ms, when a tick comes between two frames. */
		float most = joint->speed * 0.041f * per_degree + 0.05f;

		zassert_true(servo(j)->enabled);
		zassert_true(servo(j)->farthest <= most, "%s: %d thousandths of a degree at once",
			     joint->name, (int)(1000 * servo(j)->farthest));
		zassert_within(is_at(j), goal[j], 0.05f, "%s", joint->name);
	}
	zassert_equal(flags(), 0);
}

/* Closed arms sent straight up, as a program for the original may do. */
ZTEST(robot, test_arms_open_before_they_go_up)
{
	static const float up[EB_JOINT_COUNT] = { 0, 0, 180.0f, 0, 180.0f, 0 };
	static const float down[EB_JOINT_COUNT] = { 0 };
	const float *goals[] = { up, down };

	for (int g = 0; g < 2; g++) {
		for (int i = 0; i < 40; i++) {
			host(true, goals[g], 10);
			eb_robot_update_joints(&robot);
			k_msleep(33);
			zassert_true(is_at(LEFT_ROLL) >= eb_arm_min_roll(is_at(LEFT_PITCH)) - 0.05f);
			zassert_true(is_at(RIGHT_ROLL) >= eb_arm_min_roll(is_at(RIGHT_PITCH)) - 0.05f);
		}
		zassert_within(is_at(LEFT_PITCH), goals[g][LEFT_PITCH], 0.05f);
		zassert_within(is_at(RIGHT_ROLL), g == 0 ? 15.0f : 0.0f, 0.05f);
	}
}

/* A program that sends one frame and no more, as the original's demos do. */
ZTEST(robot, test_one_frame_is_enough)
{
	static const float goal[EB_JOINT_COUNT] = { 0, 10.0f, 90.0f, 0, 0, 80.0f };

	host(true, goal, -1);
	eb_robot_update_joints(&robot);
	zassert_true(is_at(BODY) < 20.0f, "not at once");
	silence(1000);
	zassert_within(is_at(BODY), 80.0f, 0.05f);
	zassert_within(is_at(LEFT_PITCH), 90.0f, 0.05f);
	/* It holds the pose for the default time, then rests. */
	silence(CONFIG_EB_HOLD_MS - 2500);
	zassert_true(servo(BODY)->enabled);
	zassert_within(is_at(BODY), 80.0f, 0.05f);
	silence(5000);
	zassert_false(servo(BODY)->enabled);
	zassert_within(is_at(BODY), 0.0f, 0.05f);
}

ZTEST(robot, test_it_rests_when_the_program_is_gone_and_comes_back)
{
	static const float goal[EB_JOINT_COUNT] = { -10.0f, 20.0f, 170.0f, 0, 45.0f, -60.0f };

	frames(true, goal, 1500);
	zassert_within(is_at(BODY), -60.0f, 0.05f);
	silence(900);                           /* it asked for one second */
	zassert_true(servo(BODY)->enabled);
	zassert_equal(flags(), 0);
	silence(1500);
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		zassert_false(servo(j)->enabled, "motor %d", j + 1);
		zassert_within(is_at(j), 0.0f, 0.05f, "joint %d", j + 1);
	}
	zassert_equal(flags(), EB_STATUS_PARKED);
	servo_emul_reset_counters();
	silence(5000);
	zassert_equal(servo(BODY)->writes, 0, "at rest, the bus is quiet");

	frames(true, goal, 1500);
	zassert_true(servo(BODY)->enabled);
	zassert_within(is_at(BODY), -60.0f, 0.05f);
	zassert_equal(flags(), 0);
}

ZTEST(robot, test_a_program_may_ask_to_hold_the_pose_for_ever)
{
	static const float goal[EB_JOINT_COUNT] = { 0, 0, 0, 0, 0, 50.0f };

	host(true, goal, 0);
	silence(10 * 60 * 1000);
	zassert_true(servo(BODY)->enabled);
	zassert_within(is_at(BODY), 50.0f, 0.05f);
	/* But not when the cable, or the PC, is gone. */
	eb_robot_host_gone(&robot);
	silence(1000);
	zassert_false(servo(BODY)->enabled);
	zassert_within(is_at(BODY), 0.0f, 0.05f);
}

ZTEST(robot, test_a_frame_while_it_goes_to_rest)
{
	static const float goal[EB_JOINT_COUNT] = { 0, 0, 0, 0, 0, 90.0f };

	frames(true, goal, 800);
	silence(1150);
	zassert_true(robot.parking);
	zassert_true(is_at(BODY) < 80.0f, "on its way");
	servo_emul_reset_counters();
	frames(true, goal, 800);
	zassert_within(is_at(BODY), 90.0f, 0.05f);
	zassert_equal(servo(BODY)->enable_cmds, 0, "the motors never went off");
}

ZTEST(robot, test_a_blocked_joint_gives_way)
{
	static const float goal[EB_JOINT_COUNT] = { 0, 0, 90.0f, 0, 0, 0 };
	static const float other[EB_JOINT_COUNT] = { 0, 0, 40.0f, 0, 0, 0 };
	struct servo_emul_state *arm = servo(LEFT_PITCH);

	arm->stuck = true;
	frames(true, goal, 1000);
	zassert_within(arm->setpoint, eb_joint_model_to_servo(&eb_joints[LEFT_PITCH], 90.0f), 0.1f, "it pushes");
	zassert_equal(flags(), 0);
	frames(true, goal, 700);
	zassert_within(arm->setpoint, arm->angle, 0.1f, "it gave way");
	zassert_equal(flags(), BIT(LEFT_PITCH));
	frames(true, goal, 3000);
	zassert_within(arm->setpoint, arm->angle, 0.1f, "and does not insist");
	/* The others still work. */
	zassert_true(servo(BODY)->enabled);

	/* Another set-point: it tries again, for as long. */
	frames(true, other, 500);
	zassert_equal(flags(), 0);
	zassert_within(arm->setpoint, eb_joint_model_to_servo(&eb_joints[LEFT_PITCH], 40.0f), 0.1f);
	arm->stuck = false;
	frames(true, other, 500);
	zassert_within(is_at(LEFT_PITCH), 40.0f, 0.05f);
}

/* The arms' roll servos turn only 8 and 12 degrees: a share of that counts as far away. */
ZTEST(robot, test_a_blocked_roll_joint_gives_way)
{
	static const float open[EB_JOINT_COUNT] = { 0, 30.0f, 0, 30.0f, 0, 0 };

	servo(LEFT_ROLL)->stuck = servo(RIGHT_ROLL)->stuck = true;
	frames(true, open, 1700);
	zassert_equal(flags(), BIT(LEFT_ROLL) | BIT(RIGHT_ROLL));
}

ZTEST(robot, test_it_lets_go_even_if_something_blocks_the_way_to_rest)
{
	static const float goal[EB_JOINT_COUNT] = { 0, 0, 0, 0, 0, 60.0f };

	frames(true, goal, 800);
	servo(BODY)->stuck = true;
	silence(1000 + 3500);
	zassert_false(servo(BODY)->enabled);
	zassert_true((flags() & EB_STATUS_PARKED) != 0);
}

ZTEST(robot, test_with_the_motors_off_the_joints_follow_the_hand)
{
	static const float goal[EB_JOINT_COUNT] = { 0 };

	frames(false, goal, 100);
	put(RIGHT_PITCH, 70.0f);
	frames(false, goal, 100);
	zassert_within(robot.angle[RIGHT_PITCH], 70.0f, 0.05f);
	zassert_within(servo(RIGHT_PITCH)->setpoint, servo(RIGHT_PITCH)->angle, 0.01f,
		       "nothing would jump if the motors came on");
	silence(CONFIG_EB_HOLD_MS + 5000);
	zassert_false(servo(RIGHT_PITCH)->enabled);
	zassert_equal(flags() & EB_STATUS_PARKED, 0, "there was nothing to let go of");
}

ZTEST(robot, test_set_points_that_are_not_for_this_robot)
{
	static const float good[EB_JOINT_COUNT] = { 5.0f, 0, 0, 0, 0, 20.0f };
	static const float bad[EB_JOINT_COUNT] = { 40.0f, -5.0f, NAN, INFINITY, -INFINITY, 1e30f };

	frames(true, good, 600);
	frames(true, bad, 600);
	zassert_within(is_at(HEAD), 5.0f, 0.05f, "each stays with its last good one");
	zassert_within(is_at(BODY), 20.0f, 0.05f);
	for (int j = 1; j < BODY; j++) {
		zassert_within(is_at(j), 0.0f, 0.05f);
	}
	zassert_equal(flags(), 0);
}

ZTEST(robot, test_a_missing_servo)
{
	static const float goal[EB_JOINT_COUNT] = { 0, 0, 0, 0, 0, 30.0f };
	uint8_t status[EB_STATUS_BYTES];

	servo(HEAD)->offline = true;
	frames(true, goal, 600);
	eb_robot_status(&robot, status);
	zassert_equal(status[EB_STATUS_MISSING_OFF], BIT(HEAD));
	zassert_within(is_at(BODY), 30.0f, 0.05f, "the others go on");
	servo(HEAD)->offline = false;
	frames(true, goal, 100);
	eb_robot_status(&robot, status);
	zassert_equal(status[EB_STATUS_MISSING_OFF], 0);
}

ZTEST_SUITE(robot, NULL, NULL, before_each, NULL, NULL);
