/*
 * Potentiometer reading: the `io-channels` of the electronbot,servodrive node.
 */
#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/drivers/adc.h>
#include <zephyr/logging/log.h>

#include "pot.h"

LOG_MODULE_REGISTER(sd_pot, LOG_LEVEL_INF);

#define SERVO_NODE DT_COMPAT_GET_ANY_STATUS_OKAY(electronbot_servodrive)

static const struct adc_dt_spec adc = ADC_DT_SPEC_GET(SERVO_NODE);

int sd_pot_init(void)
{
	if (!adc_is_ready_dt(&adc)) {
		LOG_ERR("ADC not ready");
		return -ENODEV;
	}
	return adc_channel_setup_dt(&adc);
}

int sd_pot_read(void)
{
	uint16_t sample;
	struct adc_sequence seq = {
		.buffer = &sample,
		.buffer_size = sizeof(sample),
	};
	int ret;

	ret = adc_sequence_init_dt(&adc, &seq);
	if (ret == 0) {
		ret = adc_read_dt(&adc, &seq);
	}
	return ret < 0 ? ret : sample;
}
