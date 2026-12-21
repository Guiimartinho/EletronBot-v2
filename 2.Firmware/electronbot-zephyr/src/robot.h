/*
 * Joint state of the robot: what the host asked for and what the servos
 * report, as the original firmware's Robot class (Bsp/robot.cpp) and main
 * loop (UserApp/main.cpp) handle it.
 */
#ifndef ELECTRONBOT_ROBOT_H_
#define ELECTRONBOT_ROBOT_H_

#include <stdbool.h>
#include <stdint.h>

#include "protocol.h"

struct eb_robot {
	bool enabled;                      /* last enable flag from the host */
	float setpoint[EB_JOINT_COUNT];    /* model angles from the host */
	float servo_angle[EB_JOINT_COUNT]; /* last angle each servo reported */
	float angle[EB_JOINT_COUNT];       /* model angles sent to the host */
	bool online[EB_JOINT_COUNT];       /* the servo answered last time */
	uint32_t bus_errors;
};

/* Reset the state and move every joint to model angle 0, as the original
 * does at boot. */
void eb_robot_init(struct eb_robot *r);

/* Take a chunk's extra data: when the enable flag changes, switch the
 * motors; then store the six set-points. */
void eb_robot_apply_extra(struct eb_robot *r, const uint8_t extra[EB_EXTRA_BYTES]);

/* After the 4 chunks of a frame: send each set-point to its servo and read
 * the angle back. */
void eb_robot_update_joints(struct eb_robot *r);

/* The 32 bytes sent to the host before each chunk: byte 0 is 0, bytes 1..24
 * the six model angles (float32 LE), the rest 0. */
void eb_robot_status(const struct eb_robot *r, uint8_t out[EB_STATUS_BYTES]);

#endif /* ELECTRONBOT_ROBOT_H_ */
