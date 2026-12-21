/*
 * The DCE control step, as Motor::CalcDceOutput and Motor::SetTorqueLimit in
 * the original firmware.
 */
#include "dce.h"

static float clamp(float v, float limit)
{
	if (v > limit) {
		return limit;
	}
	if (v < -limit) {
		return -limit;
	}
	return v;
}

void sd_dce_set_torque_limit(struct sd_dce *d, float fraction)
{
	if (fraction > 1.0f) {
		fraction = 1.0f;
	} else if (fraction < 0.0f) {
		fraction = 0.0f;
	}
	d->torque_limit = fraction * SD_DCE_OUTPUT_FULL;
}

float sd_dce_calc(struct sd_dce *d, float input_pos, float input_vel)
{
	float error_pos = input_pos - d->set_point_pos;
	float error_vel = input_vel - d->set_point_vel;
	float delta_pos = error_pos - d->last_error;

	d->last_error = error_pos;
	d->integral_pos = clamp(d->integral_pos + error_pos, SD_DCE_INTEGRAL_LIMIT);
	d->integral_vel = clamp(d->integral_vel + error_vel, SD_DCE_INTEGRAL_LIMIT);

	d->output = d->kp * error_pos + d->ki * d->integral_pos +
		    d->kv * d->integral_vel + d->kd * delta_pos;
	d->output = clamp(d->output, d->torque_limit);
	return d->output;
}
