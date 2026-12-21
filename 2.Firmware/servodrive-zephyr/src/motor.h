/*
 * The joint motor: a brushed DC motor on an H-bridge driven by two PWM
 * channels, as the original board (TIM3 CH1 and CH2 at 48 kHz, compare
 * values 0..1000).
 */
#ifndef SERVODRIVE_MOTOR_H_
#define SERVODRIVE_MOTOR_H_

#include <stdbool.h>
#include <stdint.h>

#define SD_MOTOR_PWM_FULL 1000

int sd_motor_init(void);

/* The original Motor::SetPwm: a positive value drives channel 2, a negative
 * one channel 1, capped at full; both channels are off while disabled. */
void sd_motor_set_pwm(int16_t pwm, bool enabled);

/* The duty last set on each channel, 0..SD_MOTOR_PWM_FULL. */
void sd_motor_get_duty(uint16_t *ch1, uint16_t *ch2);

#endif /* SERVODRIVE_MOTOR_H_ */
