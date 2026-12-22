/*
 * The chest's sensors on the emulated bus, as Zephyr's drivers and the firmware use them:
 * the MPU6050, which measures a made-up world (world.h), and the PAJ7620U2, whose hand is
 * the test's.
 */
#ifndef CHIPS_H_
#define CHIPS_H_

#include <stdbool.h>
#include <stdint.h>

#include "world.h"

struct chips {
	struct world world;     /* it moves on 20 ms at each reading of the MPU6050 */
	uint32_t readings;
	uint16_t hand;          /* the PAJ7620U2's flags, until they are read */
	bool no_motion, no_gestures;    /* it does not answer */
	bool lost_power;        /* the MPU6050 slept again: all zeros */
	uint8_t imu[128];       /* its registers */
	uint8_t paj[2][256];    /* its two banks */
	bool paj_awake;
};

extern struct chips chips;

#endif /* CHIPS_H_ */
