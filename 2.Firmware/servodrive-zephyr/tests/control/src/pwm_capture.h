/*
 * Test PWM controller: records the pulse of each channel.
 */
#ifndef PWM_CAPTURE_H_
#define PWM_CAPTURE_H_

#include <stdint.h>

/* Duty of a channel as a fraction, 0..1. */
double pwm_capture_fraction(uint32_t channel);

/* Duty of a channel in per mille, rounded down. */
uint16_t pwm_capture_duty(uint32_t channel);

#endif /* PWM_CAPTURE_H_ */
