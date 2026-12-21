/*
 * H-bridge on two PWM channels: the `pwms` of the electronbot,servodrive node,
 * channel 1 then channel 2.
 */
#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/drivers/pwm.h>
#include <zephyr/logging/log.h>

#include "motor.h"

LOG_MODULE_REGISTER(sd_motor, LOG_LEVEL_INF);

#define SERVO_NODE DT_COMPAT_GET_ANY_STATUS_OKAY(electronbot_servodrive)

static const struct pwm_dt_spec channel[2] = {
	PWM_DT_SPEC_GET_BY_IDX(SERVO_NODE, 0),
	PWM_DT_SPEC_GET_BY_IDX(SERVO_NODE, 1),
};
static uint16_t duty[2];

static void set_duty(int ch, uint16_t value)
{
	uint32_t pulse = (uint32_t)((uint64_t)channel[ch].period * value / SD_MOTOR_PWM_FULL);

	duty[ch] = value;
	(void)pwm_set_pulse_dt(&channel[ch], pulse);
}

int sd_motor_init(void)
{
	if (!pwm_is_ready_dt(&channel[0]) || !pwm_is_ready_dt(&channel[1])) {
		LOG_ERR("PWM not ready");
		return -ENODEV;
	}
	set_duty(0, 0);
	set_duty(1, 0);
	return 0;
}

void sd_motor_set_pwm(int16_t pwm, bool enabled)
{
	if (!enabled) {
		set_duty(0, 0);
		set_duty(1, 0);
	} else if (pwm >= 0) {
		set_duty(0, 0);
		set_duty(1, pwm > SD_MOTOR_PWM_FULL ? SD_MOTOR_PWM_FULL : pwm);
	} else {
		set_duty(0, pwm < -SD_MOTOR_PWM_FULL ? SD_MOTOR_PWM_FULL : -pwm);
		set_duty(1, 0);
	}
}

void sd_motor_get_duty(uint16_t *ch1, uint16_t *ch2)
{
	*ch1 = duty[0];
	*ch2 = duty[1];
}
