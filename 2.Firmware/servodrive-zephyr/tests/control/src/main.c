/*
 * The ServoDrive firmware in a closed loop on native_sim: its own sources, an
 * emulated motor and potentiometer (plant.c), and the head firmware's own
 * servo bus code (2.Firmware/electronbot-zephyr/src/servo_bus.c) as the I2C
 * controller. What is checked comes from the original ServoDrive firmware
 * (legacy/2.Firmware/ServoDrive-fw-ll): its answers, its control law, its
 * settings and their defaults.
 */
#include <math.h>
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/drivers/i2c.h>
#include <zephyr/storage/flash_map.h>
#include <zephyr/ztest.h>

/* ServoDrive firmware */
#include "app.h"
#include "config.h"
#include "dce.h"
#include "i2c_target.h"
#include "motor.h"
#include "servo.h"

/* Head firmware */
#include "protocol.h"
#include "servo_bus.h"

#include "plant.h"
#include "pwm_capture.h"

/* zassert_within on floats, compared as doubles (-Wdouble-promotion). */
#define zassert_near(a, b, d, ...)                                                                 \
	zassert_within((double)(a), (double)(b), (double)(d), ##__VA_ARGS__)

/* A board out of the box has id 12: 7-bit address 0x06, the body joint. */
#define FRESH_ADDR 0x06

static const struct device *const head_bus = DEVICE_DT_GET(DT_NODELABEL(eb_servo_i2c));

static void message(uint8_t msg[SD_MSG_LEN], uint8_t op, float value)
{
	msg[0] = op;
	eb_put_le_float(&msg[1], value);
}

/* One command as the head sends it: a 5-byte write, then a 5-byte read. */
static void transact(uint8_t addr, const uint8_t cmd[SD_MSG_LEN], uint8_t reply[SD_MSG_LEN])
{
	zassert_ok(i2c_write(head_bus, cmd, SD_MSG_LEN, addr));
	zassert_ok(i2c_read(head_bus, reply, SD_MSG_LEN, addr));
}

static float command(uint8_t op, float value)
{
	float reply;

	zassert_ok(eb_servo_command(FRESH_ADDR, op, value, &reply), "opcode 0x%02x", op);
	return reply;
}

static void settle_at(float angle)
{
	command(SD_OP_SET_ANGLE, angle);
	k_msleep(2000);
	zassert_near(plant_angle(), angle, 1.0, "at %f, not %f", plant_angle(), (double)angle);
}

static void assert_config_equal(const struct sd_config *a, const struct sd_config *b)
{
	zassert_equal(a->node_id, b->node_id);
	zassert_equal(a->init_pos, b->init_pos);
	zassert_equal(a->torque_limit, b->torque_limit);
	zassert_equal(a->velocity_limit, b->velocity_limit);
	zassert_equal(a->adc_at_angle_min, b->adc_at_angle_min);
	zassert_equal(a->adc_at_angle_max, b->adc_at_angle_max);
	zassert_equal(a->angle_min, b->angle_min);
	zassert_equal(a->angle_max, b->angle_max);
	zassert_equal(a->kp, b->kp);
	zassert_equal(a->kv, b->kv);
	zassert_equal(a->ki, b->ki);
	zassert_equal(a->kd, b->kd);
	zassert_equal(a->enable_on_boot, b->enable_on_boot);
}

/* Settings as written to flash, read back as after a power cycle. */
static void reload_config(void)
{
	struct sd_config live = sd_config;

	sd_config_flush();
	zassert_ok(sd_config_load());
	assert_config_equal(&sd_config, &live);
}

static void *suite_setup(void)
{
	const struct flash_area *fa;

	/* Nothing stored yet, as on a new board. */
	zassert_ok(flash_area_open(PARTITION_ID(storage_partition), &fa));
	zassert_ok(flash_area_erase(fa, 0, fa->fa_size));
	flash_area_close(fa);

	plant_init(45.0);
	zassert_ok(eb_servo_bus_init());
	zassert_ok(sd_app_start());
	k_msleep(50);
	return NULL;
}

ZTEST_SUITE(servodrive, NULL, suite_setup, NULL, NULL, NULL);

ZTEST(servodrive, test_00_dce_is_the_original_law)
{
	struct sd_dce d = {.kp = 10.0f, .kd = 50.0f, .set_point_pos = 90.0f};
	struct sd_dce i = {.ki = 1.0f};
	struct sd_dce v = {.kv = 1.0f, .set_point_vel = 2.0f};

	float out;

	/* error = measured - set point; kd acts on the change of the error. */
	sd_dce_set_torque_limit(&d, 0.5f);
	out = sd_dce_calc(&d, 80.0f, 0.0f);
	zassert_near(out, -500.0f, 1e-3, "clamped at the limit, not %f", (double)out);
	out = sd_dce_calc(&d, 85.0f, 0.0f);
	zassert_near(out, 10.0f * -5.0f + 50.0f * 5.0f, 1e-3);
	out = sd_dce_calc(&d, 90.0f, 0.0f);
	zassert_near(out, 50.0f * 5.0f, 1e-3);

	/* The error sum stops at 500. */
	sd_dce_set_torque_limit(&i, 1.0f);
	for (int n = 0; n < 10; n++) {
		sd_dce_calc(&i, 100.0f, 0.0f);
	}
	zassert_near(i.integral_pos, 500.0f, 1e-3);
	zassert_near(i.output, 500.0f, 1e-3);

	/* kv sums the velocity error, measured velocity - set velocity. */
	sd_dce_set_torque_limit(&v, 1.0f);
	for (int n = 0; n < 3; n++) {
		sd_dce_calc(&v, 0.0f, 0.0f);
	}
	zassert_near(v.output, -6.0f, 1e-3);

	/* The torque limit is a fraction of full PWM, clamped to 0..1. */
	sd_dce_set_torque_limit(&d, 3.0f);
	zassert_near(d.torque_limit, 1000.0f, 1e-3);
	sd_dce_set_torque_limit(&d, -1.0f);
	zassert_near(d.torque_limit, 0.0f, 1e-3);
}

ZTEST(servodrive, test_01_defaults_on_first_boot)
{
	uint32_t ticks;

	/* The original's defaults (configurations.h, main1.cpp)... */
	assert_config_equal(&sd_config, &sd_config_defaults);
	zassert_equal(sd_config.node_id, 12);
	zassert_equal(sd_i2c_target_address(), FRESH_ADDR);
	zassert_equal(sd_config.kp, 10.0f);
	zassert_equal(sd_config.kd, 50.0f);
	zassert_equal(sd_config.torque_limit, 0.5f);
	zassert_equal(sd_config.init_pos, 90.0f);

	/* ...stored on the first boot, as the original does. */
	reload_config();
	assert_config_equal(&sd_config, &sd_config_defaults);

	/* Motor off, the set point at the start position. */
	zassert_false(sd_servo.enabled);
	zassert_equal(sd_servo.dce.set_point_pos, 90.0f);
	zassert_equal(sd_servo.dce.torque_limit, 500.0f);
	zassert_equal(pwm_capture_duty(1), 0);
	zassert_equal(pwm_capture_duty(2), 0);

	/* The control loop runs at 200 Hz. */
	ticks = sd_servo.ticks;
	k_msleep(1000);
	ticks = sd_servo.ticks - ticks;
	zassert_near(ticks, SD_CONTROL_HZ, 1, "%u periods in 1 s", ticks);
}

ZTEST(servodrive, test_02_answers_with_the_angle)
{
	uint8_t cmd[SD_MSG_LEN];
	uint8_t reply[SD_MSG_LEN];
	float angle;

	message(cmd, SD_OP_GET_ANGLE, 0.0f);
	transact(FRESH_ADDR, cmd, reply);
	zassert_equal(reply[0], SD_OP_GET_ANGLE, "the opcode comes back first");
	zassert_near(eb_get_le_float(&reply[1]), 45.0f, 0.1f, "the potentiometer's angle");

	/* Through the head's own code. */
	zassert_ok(eb_servo_command(FRESH_ADDR, EB_SERVO_OP_GET_ANGLE, 0.0f, &angle));
	zassert_near(angle, plant_angle(), 0.1);
}

ZTEST(servodrive, test_03_enable_answer_is_stale)
{
	uint8_t cmd[SD_MSG_LEN] = {SD_OP_ENABLE, 1};
	uint8_t before[SD_MSG_LEN];
	uint8_t reply[SD_MSG_LEN];

	message(before, SD_OP_GET_ANGLE, 0.0f);
	transact(FRESH_ADDR, before, before);

	/* The original does not update the answer for 0xff: bytes 1-4 are
	 * those of the previous command. */
	transact(FRESH_ADDR, cmd, reply);
	zassert_equal(reply[0], SD_OP_ENABLE);
	zassert_mem_equal(&reply[1], &before[1], 4);
	zassert_true(sd_servo.enabled);

	/* Enabled, the joint goes from 45 to the start set point, 90. */
	k_msleep(2000);
	zassert_near(plant_angle(), 90.0, 1.0);
}

ZTEST(servodrive, test_04_follows_set_points)
{
	double peak = 0.0;
	double angle;
	float reply;

	/* Up: channel 1 drives (channel 2 only brakes near the end: the kd
	 * term), no overshoot, settled within 2 s. */
	command(SD_OP_SET_ANGLE, 120.0f);
	for (int n = 0; n < 200; n++) {
		k_msleep(10);
		peak = MAX(peak, plant_angle());
		if (n < 10) {
			zassert_true(pwm_capture_duty(1) > 0, "channel 1 drives up");
			zassert_equal(pwm_capture_duty(2), 0);
		}
	}
	angle = plant_angle();
	zassert_near(angle, 120.0, 1.0, "at %f", angle);
	zassert_true(peak < 121.0, "overshoot to %f", peak);

	/* Down: channel 2. */
	command(SD_OP_SET_ANGLE, 30.0f);
	k_msleep(100);
	zassert_true(pwm_capture_duty(2) > 0);
	zassert_equal(pwm_capture_duty(1), 0);
	k_msleep(1900);
	zassert_near(plant_angle(), 30.0, 1.0);

	/* The answer to a set point is the angle before it. */
	reply = command(SD_OP_SET_ANGLE, 30.0f);
	angle = plant_angle();
	zassert_near(reply, angle, 0.1);
}

ZTEST(servodrive, test_05_torque_limit)
{
	uint16_t peak = 0;

	/* 0x03: a limit for now, not stored. */
	command(SD_OP_SET_TORQUE, 0.2f);
	zassert_near(sd_servo.dce.torque_limit, 200.0f, 1e-3);
	command(SD_OP_SET_ANGLE, 150.0f);
	for (int n = 0; n < 100; n++) {
		k_msleep(10);
		peak = MAX(peak, MAX(pwm_capture_duty(1), pwm_capture_duty(2)));
	}
	zassert_true(peak <= 200 && peak >= 199, "peak duty %u", peak);
	zassert_equal(sd_config.torque_limit, 0.5f, "0x03 is not stored");

	/* Full torque: the whole PWM range. */
	command(SD_OP_SET_TORQUE, 1.0f);
	command(SD_OP_SET_ANGLE, 20.0f);
	k_msleep(20);
	zassert_true(pwm_capture_duty(2) >= 999, "duty %u", pwm_capture_duty(2));

	command(SD_OP_SET_TORQUE, 0.5f);
	settle_at(20.0f);
}

ZTEST(servodrive, test_06_disable_stops_the_motor)
{
	double coasted;

	command(SD_OP_SET_ANGLE, 100.0f);
	k_msleep(50);
	zassert_true(pwm_capture_duty(1) > 0);

	zassert_ok(eb_servo_enable(FRESH_ADDR, false));
	k_msleep(10);
	zassert_false(sd_servo.enabled);
	zassert_equal(pwm_capture_duty(1), 0);
	zassert_equal(pwm_capture_duty(2), 0);
	k_msleep(200);
	coasted = plant_angle();
	k_msleep(500);
	zassert_near(plant_angle(), coasted, 0.01, "the motor still drives");

	zassert_ok(eb_servo_enable(FRESH_ADDR, true));
	settle_at(100.0f);
}

ZTEST(servodrive, test_07_settings_are_stored)
{
	float set_point = sd_servo.dce.set_point_pos;

	/* 0x22..0x27: applied now and stored, as the original. */
	command(SD_OP_SET_KP, 12.5f);
	command(SD_OP_SET_KI, 0.01f);
	command(SD_OP_SET_KV, 0.0f);
	command(SD_OP_SET_KD, 40.0f);
	command(SD_OP_SET_TORQUE_LIMIT, 0.8f);
	command(SD_OP_SET_INIT_POS, 100.0f);

	zassert_equal(sd_servo.dce.kp, 12.5f);
	zassert_equal(sd_servo.dce.ki, 0.01f);
	zassert_equal(sd_servo.dce.kd, 40.0f);
	zassert_near(sd_servo.dce.torque_limit, 800.0f, 1e-3);
	zassert_equal(sd_servo.dce.set_point_pos, set_point, "0x27 does not move the joint");

	reload_config();
	zassert_equal(sd_config.kp, 12.5f);
	zassert_equal(sd_config.ki, 0.01f);
	zassert_equal(sd_config.kd, 40.0f);
	zassert_equal(sd_config.torque_limit, 0.8f);
	zassert_equal(sd_config.init_pos, 100.0f);

	command(SD_OP_SET_KP, 10.0f);
	command(SD_OP_SET_KI, 0.0f);
	command(SD_OP_SET_KD, 50.0f);
	command(SD_OP_SET_TORQUE_LIMIT, 0.5f);
	command(SD_OP_SET_INIT_POS, 90.0f);
	reload_config();
	assert_config_equal(&sd_config, &sd_config_defaults);
}

ZTEST(servodrive, test_08_new_address)
{
	float angle;

	/* 0x21 with the head joint's id: answered at the old address, then
	 * the board moves to the new one, and keeps it. */
	zassert_ok(eb_servo_set_id(FRESH_ADDR, 0x02));
	k_msleep(5);
	zassert_equal(sd_i2c_target_address(), 0x01);
	zassert_ok(eb_servo_command(0x01, EB_SERVO_OP_GET_ANGLE, 0.0f, &angle));
	zassert_near(angle, plant_angle(), 0.1);
	zassert_not_ok(eb_servo_command(FRESH_ADDR, EB_SERVO_OP_GET_ANGLE, 0.0f, &angle));
	reload_config();
	zassert_equal(sd_config.node_id, 0x02);

	/* Address 0 is the general call: refused, the board would be lost. */
	zassert_ok(eb_servo_set_id(0x01, 0x00));
	k_msleep(5);
	zassert_equal(sd_i2c_target_address(), 0x01);

	zassert_ok(eb_servo_set_id(0x01, 12));
	k_msleep(5);
	zassert_equal(sd_i2c_target_address(), FRESH_ADDR);
	reload_config();
	zassert_equal(sd_config.node_id, 12);
}

ZTEST(servodrive, test_09_velocity)
{
	float velocity;
	double expected;

	/* The original never measures the velocity (0x12 answers 0); this
	 * firmware answers in degrees per control period. */
	settle_at(30.0f);
	command(SD_OP_SET_ANGLE, 150.0f);
	k_msleep(150);
	velocity = command(SD_OP_GET_VELOCITY, 0.0f);
	expected = plant_speed() / SD_CONTROL_HZ;
	zassert_near(velocity, expected, 0.2, "%f deg per period, joint %f", (double)velocity,
		       expected);
	zassert_true(velocity > 1.0f);

	k_msleep(2000);
	velocity = command(SD_OP_GET_VELOCITY, 0.0f);
	zassert_near(velocity, 0.0f, 0.1f);

	/* 0x02 sets the velocity set point (used by kv only) and answers
	 * with the velocity. */
	velocity = command(SD_OP_SET_VELOCITY, 5.0f);
	zassert_near(velocity, 0.0f, 0.1f);
	zassert_equal(sd_servo.dce.set_point_vel, 5.0f);
	command(SD_OP_SET_VELOCITY, 0.0f);
}

ZTEST(servodrive, test_10_malformed_commands)
{
	float set_point = sd_servo.dce.set_point_pos;
	float kp = sd_servo.dce.kp;
	uint8_t cmd[SD_MSG_LEN + 1];
	uint8_t before[SD_MSG_LEN];
	uint8_t reply[SD_MSG_LEN];

	message(before, SD_OP_GET_ANGLE, 0.0f);
	transact(FRESH_ADDR, before, before);

	/* A short write is dropped; the next read gives the last answer. */
	message(cmd, SD_OP_SET_ANGLE, 10.0f);
	zassert_ok(i2c_write(head_bus, cmd, 3, FRESH_ADDR));
	zassert_ok(i2c_read(head_bus, reply, SD_MSG_LEN, FRESH_ADDR));
	zassert_mem_equal(reply, before, SD_MSG_LEN);
	zassert_equal(sd_servo.dce.set_point_pos, set_point);

	/* A sixth byte is refused. */
	message(cmd, SD_OP_GET_ANGLE, 0.0f);
	cmd[SD_MSG_LEN] = 0;
	zassert_not_ok(i2c_write(head_bus, cmd, SD_MSG_LEN + 1, FRESH_ADDR));

	/* NaN or infinity would stay in the controller's sums for good:
	 * ignored, but answered. */
	message(cmd, SD_OP_SET_ANGLE, NAN);
	transact(FRESH_ADDR, cmd, reply);
	zassert_equal(reply[0], SD_OP_SET_ANGLE);
	zassert_equal(sd_servo.dce.set_point_pos, set_point);
	message(cmd, SD_OP_SET_KP, INFINITY);
	transact(FRESH_ADDR, cmd, reply);
	zassert_equal(sd_servo.dce.kp, kp);

	/* An unknown opcode is echoed, with the previous answer's bytes. */
	message(before, SD_OP_GET_ANGLE, 0.0f);
	transact(FRESH_ADDR, before, before);
	message(cmd, 0x55, 1.0f);
	transact(FRESH_ADDR, cmd, reply);
	zassert_equal(reply[0], 0x55);
	zassert_mem_equal(&reply[1], &before[1], 4);
}
