/*
 * DCE, the ServoDrive position controller: the control law of the original
 * firmware (legacy/2.Firmware/ServoDrive-fw-ll/src/motor.cpp), unchanged, so
 * gains tuned for the original work here too.
 *
 *   error  = measured position - set point
 *   output = kp * error + ki * sum(error) + kv * sum(velocity error)
 *            + kd * (error - previous error)
 *
 * Both sums are clamped to +-500 and the output to the torque limit, a
 * fraction of full PWM (0..1 gives 0..1000). A positive output drives
 * H-bridge channel 2, which turns the joint towards smaller angles.
 */
#ifndef SERVODRIVE_DCE_H_
#define SERVODRIVE_DCE_H_

#define SD_DCE_INTEGRAL_LIMIT 500.0f
#define SD_DCE_OUTPUT_FULL    1000.0f

struct sd_dce {
	float kp;
	float kv;
	float ki;
	float kd;
	float set_point_pos;
	float set_point_vel;
	float integral_pos;
	float integral_vel;
	float last_error;
	float output;
	float torque_limit; /* 0..SD_DCE_OUTPUT_FULL */
};

/* Torque limit as a fraction of full PWM, clamped to 0..1. */
void sd_dce_set_torque_limit(struct sd_dce *d, float fraction);

/* One control step; returns the clamped output. */
float sd_dce_calc(struct sd_dce *d, float input_pos, float input_vel);

#endif /* SERVODRIVE_DCE_H_ */
