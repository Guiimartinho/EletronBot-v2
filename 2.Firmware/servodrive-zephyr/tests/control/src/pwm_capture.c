/*
 * Test PWM controller (electronbot,pwm-capture): one cycle per nanosecond,
 * and the last period and pulse of each channel kept for the plant.
 */
#define DT_DRV_COMPAT electronbot_pwm_capture

#include <zephyr/device.h>
#include <zephyr/drivers/pwm.h>

#include "pwm_capture.h"

#define CHANNELS 4

struct pwm_capture_data {
	uint32_t period[CHANNELS];
	uint32_t pulse[CHANNELS];
};

static struct pwm_capture_data capture;

static int set_cycles(const struct device *dev, uint32_t channel, uint32_t period_cycles,
		      uint32_t pulse_cycles, pwm_flags_t flags)
{
	ARG_UNUSED(dev);
	ARG_UNUSED(flags);
	if (channel >= CHANNELS) {
		return -EINVAL;
	}
	capture.period[channel] = period_cycles;
	capture.pulse[channel] = pulse_cycles;
	return 0;
}

static int get_cycles_per_sec(const struct device *dev, uint32_t channel, uint64_t *cycles)
{
	ARG_UNUSED(dev);
	ARG_UNUSED(channel);
	*cycles = NSEC_PER_SEC;
	return 0;
}

static DEVICE_API(pwm, pwm_capture_api) = {
	.set_cycles = set_cycles,
	.get_cycles_per_sec = get_cycles_per_sec,
};

DEVICE_DT_INST_DEFINE(0, NULL, NULL, NULL, NULL, POST_KERNEL,
		      CONFIG_KERNEL_INIT_PRIORITY_DEVICE, &pwm_capture_api);

double pwm_capture_fraction(uint32_t channel)
{
	if (channel >= CHANNELS || capture.period[channel] == 0) {
		return 0.0;
	}
	return (double)capture.pulse[channel] / capture.period[channel];
}

uint16_t pwm_capture_duty(uint32_t channel)
{
	if (channel >= CHANNELS || capture.period[channel] == 0) {
		return 0;
	}
	return (uint16_t)((uint64_t)capture.pulse[channel] * 1000 / capture.period[channel]);
}
