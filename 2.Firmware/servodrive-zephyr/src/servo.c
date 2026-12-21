/*
 * The joint's control step and command set, from the original main1.cpp and
 * motor.cpp.
 */
#include <math.h>
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/byteorder.h>

#include "motor.h"
#include "pot.h"
#include "servo.h"

LOG_MODULE_REGISTER(sd_servo, LOG_LEVEL_INF);

struct sd_servo sd_servo;

static float get_float(const uint8_t *p)
{
	uint32_t u = sys_get_le32(p);
	float f;

	memcpy(&f, &u, sizeof(f));
	return f;
}

static void put_float(uint8_t *p, float f)
{
	uint32_t u;

	memcpy(&u, &f, sizeof(u));
	sys_put_le32(u, p);
}

void sd_servo_init(const struct sd_config *cfg)
{
	memset(&sd_servo, 0, sizeof(sd_servo));
	sd_dce_set_torque_limit(&sd_servo.dce, cfg->torque_limit);
	sd_servo.dce.kp = cfg->kp;
	sd_servo.dce.ki = cfg->ki;
	sd_servo.dce.kv = cfg->kv;
	sd_servo.dce.kd = cfg->kd;
	sd_servo.dce.set_point_pos = cfg->init_pos;
	sd_servo.enabled = cfg->enable_on_boot;
}

static float raw_to_angle(int raw)
{
	float span = (float)sd_config.adc_at_angle_max - (float)sd_config.adc_at_angle_min;

	if (span == 0.0f) {
		return sd_config.angle_min;
	}
	return sd_config.angle_min + (sd_config.angle_max - sd_config.angle_min) *
					     ((float)raw - (float)sd_config.adc_at_angle_min) / span;
}

void sd_servo_tick(void)
{
	int raw = sd_pot_read();
	float angle;

	if (raw < 0) {
		/* No position: do not drive the motor blind. */
		sd_servo.pot_errors++;
		sd_motor_set_pwm(0, false);
		return;
	}

	angle = raw_to_angle(raw);
	/* The original's Motor::UpdateVelocity, which it never calls. */
	sd_servo.velocity = sd_servo.primed ? angle - sd_servo.angle : 0.0f;
	sd_servo.angle = angle;
	sd_servo.primed = true;

	/* The original also runs the DCE while disabled, and passes 0 as the
	 * measured velocity. */
	sd_dce_calc(&sd_servo.dce, angle, 0.0f);
	sd_motor_set_pwm((int16_t)sd_servo.dce.output, sd_servo.enabled);
	sd_servo.ticks++;
}

/* A setting changed by a command: applied now, stored in flash. */
static void store(float *field, float value)
{
	*field = value;
	sd_config_commit();
}

int sd_command(const uint8_t cmd[SD_MSG_LEN], uint8_t reply[SD_MSG_LEN])
{
	uint8_t op = cmd[0];
	float value = get_float(&cmd[1]);
	/* In the original a NaN stays in the controller's sums for good (they
	 * are never cleared), and a NaN gain is stored in flash. */
	bool ok = isfinite(value);
	int flags = 0;

	reply[0] = op;
	switch (op) {
	case SD_OP_SET_ANGLE:
		if (ok) {
			sd_servo.dce.set_point_pos = value;
		}
		put_float(&reply[1], sd_servo.angle);
		break;
	case SD_OP_SET_VELOCITY:
		if (ok) {
			sd_servo.dce.set_point_vel = value;
		}
		put_float(&reply[1], sd_servo.velocity);
		break;
	case SD_OP_SET_TORQUE:
		if (ok) {
			sd_dce_set_torque_limit(&sd_servo.dce, value);
		}
		put_float(&reply[1], sd_servo.angle);
		break;
	case SD_OP_GET_ANGLE:
		put_float(&reply[1], sd_servo.angle);
		break;
	case SD_OP_GET_VELOCITY:
		put_float(&reply[1], sd_servo.velocity);
		break;
	case SD_OP_SET_ID:
		/* Address 0 is the general call: the board would be lost. */
		if ((cmd[1] >> 1) != 0) {
			sd_config.node_id = cmd[1];
			sd_config_commit();
			flags |= SD_CMD_NEW_ID;
		}
		put_float(&reply[1], sd_servo.angle);
		break;
	case SD_OP_SET_KP:
	case SD_OP_SET_KI:
	case SD_OP_SET_KV:
	case SD_OP_SET_KD:
		if (ok) {
			float *gain[] = {&sd_servo.dce.kp, &sd_servo.dce.ki, &sd_servo.dce.kv,
					 &sd_servo.dce.kd};
			float *stored[] = {&sd_config.kp, &sd_config.ki, &sd_config.kv,
					   &sd_config.kd};

			*gain[op - SD_OP_SET_KP] = value;
			store(stored[op - SD_OP_SET_KP], value);
		}
		put_float(&reply[1], sd_servo.angle);
		break;
	case SD_OP_SET_TORQUE_LIMIT:
		if (ok) {
			sd_dce_set_torque_limit(&sd_servo.dce, value);
			store(&sd_config.torque_limit, value);
		}
		put_float(&reply[1], sd_servo.angle);
		break;
	case SD_OP_SET_INIT_POS:
		if (ok) {
			store(&sd_config.init_pos, value);
		}
		put_float(&reply[1], sd_servo.angle);
		break;
	case SD_OP_ENABLE:
		sd_servo.enabled = cmd[1] != 0;
		break;
	default:
		break;
	}
	return flags;
}
