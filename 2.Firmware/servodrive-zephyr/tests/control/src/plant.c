/*
 * The emulated joint. The motor reaches up to 600 deg/s at full PWM, with a
 * 30 ms time constant; channel 1 turns it towards larger angles, channel 2
 * towards smaller ones. Mechanical stops at -10 and 190 degrees. The
 * potentiometer reads 250 counts at 0 degrees and 3000 at 180 (the
 * original's default calibration), on a 12-bit ADC.
 *
 * The state advances to the current simulated time whenever it is read: by
 * the firmware's ADC reading every control period, or by a test.
 */
#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/drivers/adc/adc_emul.h>
#include <zephyr/sys/util.h>

#include "plant.h"
#include "pwm_capture.h"

#define MAX_SPEED_DPS 600.0
#define TAU_S         0.030
#define STEP_S        0.0005
#define STOP_MIN      -10.0
#define STOP_MAX      190.0

static double angle;
static double speed;
static int64_t last_ns;

static void advance(void)
{
	int64_t now = k_ticks_to_ns_floor64(k_uptime_ticks());
	double dt = (double)(now - last_ns) / NSEC_PER_SEC;
	double drive = pwm_capture_fraction(1) - pwm_capture_fraction(2);

	last_ns = now;
	while (dt > 0.0) {
		double h = MIN(dt, STEP_S);

		speed += (MAX_SPEED_DPS * drive - speed) / TAU_S * h;
		angle += speed * h;
		if (angle < STOP_MIN || angle > STOP_MAX) {
			angle = CLAMP(angle, STOP_MIN, STOP_MAX);
			speed = 0.0;
		}
		dt -= h;
	}
}

static int pot_reading(const struct device *dev, unsigned int chan, void *data, uint32_t *result)
{
	double raw;

	ARG_UNUSED(dev);
	ARG_UNUSED(chan);
	ARG_UNUSED(data);
	advance();
	raw = 250.0 + angle / 180.0 * (3000.0 - 250.0);
	*result = (uint32_t)CLAMP(raw + 0.5, 0.0, 4095.0);
	return 0;
}

void plant_init(double start)
{
	angle = start;
	speed = 0.0;
	last_ns = k_ticks_to_ns_floor64(k_uptime_ticks());
	(void)adc_emul_raw_value_func_set(DEVICE_DT_GET(DT_NODELABEL(pot_adc)), 0, pot_reading,
					  NULL);
}

double plant_angle(void)
{
	advance();
	return angle;
}

double plant_speed(void)
{
	advance();
	return speed;
}
