/*
 * Board settings kept in flash: the original BoardConfig_t
 * (legacy/2.Firmware/ServoDrive-fw-ll/include/configurations.h), with the
 * same defaults. The original keeps them in an emulated EEPROM; here they are
 * one entry of Zephyr's settings.
 */
#ifndef SERVODRIVE_CONFIG_H_
#define SERVODRIVE_CONFIG_H_

#include <stdbool.h>
#include <stdint.h>

struct sd_config {
	uint8_t node_id;           /* I2C address in the original's 8-bit form */
	float init_pos;            /* set point after power-up, degrees */
	float torque_limit;        /* fraction of full PWM, 0..1 */
	float velocity_limit;      /* stored but unused, as in the original */
	uint16_t adc_at_angle_min; /* potentiometer reading at angle_min */
	uint16_t adc_at_angle_max; /* potentiometer reading at angle_max */
	float angle_min;           /* mechanical range, degrees */
	float angle_max;
	float kp;
	float kv;
	float ki;
	float kd;
	bool enable_on_boot;
};

extern const struct sd_config sd_config_defaults;

/* The live settings. The head's commands change them. */
extern struct sd_config sd_config;

/* Load the settings from flash into sd_config. With none stored, the
 * defaults are used and stored, as the original does on its first boot. */
int sd_config_load(void);

/* Store sd_config in flash, from a work item; callable from an interrupt. */
void sd_config_commit(void);

/* Wait until a commit in progress is written. */
void sd_config_flush(void);

#endif /* SERVODRIVE_CONFIG_H_ */
