/*
 * The two sensors on the chest's board, on the servos' bus: gestures (PAJ7620U2) and motion
 * (MPU6050). A thread reads them and tells what the robot notices (senses.h).
 */
#ifndef ELECTRONBOT_SENSORS_H_
#define ELECTRONBOT_SENSORS_H_

#include <stdbool.h>
#include <stdint.h>

#include "protocol.h"
#include "senses.h"

/* What the sensors said last. */
struct eb_sensors_view {
	bool gestures, motion;          /* the sensor answers */
	float accel[3], rate[3];        /* g and degrees per second, in the robot's axes */
	struct eb_senses senses;
};

#ifdef CONFIG_EB_SENSES

/* Wake them up and start reading. One that does not answer is left out. */
void eb_sensors_start(void);

/* The robot has just moved a joint: what the sensors say may be that. `seen`: the gesture
 * sensor sees it move, because an arm passes in front of it, or because the waist turns the
 * sensor itself and everything seems to pass by. */
void eb_sensors_moved(bool seen);

/* Put what they say in the status block (protocol.h), after eb_robot_status(). */
void eb_sensors_status(uint8_t status[EB_STATUS_BYTES]);

void eb_sensors_get(struct eb_sensors_view *out);

#else

static inline void eb_sensors_start(void)
{
}

static inline void eb_sensors_moved(bool seen)
{
	(void)seen;
}

static inline void eb_sensors_status(uint8_t status[EB_STATUS_BYTES])
{
	status[EB_STATUS_MISSING_OFF] |= EB_STATUS_NO_GESTURES | EB_STATUS_NO_MOTION;
}

static inline void eb_sensors_get(struct eb_sensors_view *out)
{
	*out = (struct eb_sensors_view){ 0 };
}

#endif

#endif /* ELECTRONBOT_SENSORS_H_ */
