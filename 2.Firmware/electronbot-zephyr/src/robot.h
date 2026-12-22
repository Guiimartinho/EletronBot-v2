/*
 * Joint state of the robot: what the host asked for and what the servos
 * report, as the original firmware's Robot class (Bsp/robot.cpp) and main
 * loop (UserApp/main.cpp) handle it.
 */
#ifndef ELECTRONBOT_ROBOT_H_
#define ELECTRONBOT_ROBOT_H_

#include <stdbool.h>
#include <stdint.h>

#include "motion.h"
#include "protocol.h"

struct eb_robot {
	bool enabled;                      /* last enable flag from the host */
	float setpoint[EB_JOINT_COUNT];    /* model angles from the host */
	float servo_angle[EB_JOINT_COUNT]; /* last angle each servo reported */
	float told[EB_JOINT_COUNT];        /* and the last it was sent */
	float angle[EB_JOINT_COUNT];       /* model angles sent to the host */
	bool online[EB_JOINT_COUNT];       /* the servo answered last time */
	uint32_t bus_errors;
	int64_t heard;                     /* when the host last sent something, */
	uint32_t hold_ms;                  /* and how long to wait for more; 0: for ever */
	bool alone;                        /* no program has it */
#ifdef CONFIG_EB_SAFETY
	struct eb_motion motion;           /* where the servos are told to be */
	int64_t updated;                   /* when the joints last moved on */
	bool moving;                       /* some joint has not arrived */
	bool parking;                      /* on the way to rest, with no host */
	bool parked;                       /* there, with the motors off */
#endif
};

/* Reset the state and find out where the joints are, with the motors off.
 * (Without CONFIG_EB_SAFETY: tell every joint model angle 0, as the original
 * does at boot.) */
void eb_robot_init(struct eb_robot *r);

/* Take a chunk's extra data: when the enable flag changes, switch the
 * motors; then store the six set-points. */
void eb_robot_apply_extra(struct eb_robot *r, const uint8_t extra[EB_EXTRA_BYTES]);

/* After the 4 chunks of a frame: move the joints on towards their set-points,
 * as fast as they may, and read their angles back. */
void eb_robot_update_joints(struct eb_robot *r);

/* Between the host's transfers: move the joints on if no frame did, and when
 * the host has been quiet for too long, take it for gone. Call it again within
 * the milliseconds it returns. */
uint32_t eb_robot_tick(struct eb_robot *r);

/* The program that has the robot is still there, though it sends no frame now. */
void eb_robot_host_waits(struct eb_robot *r);

/* No program has the robot any more: go to rest now. */
void eb_robot_host_gone(struct eb_robot *r);

/* The 32 bytes sent to the host before each chunk: byte 0 is 0, bytes 1..24
 * the six model angles (float32 LE), then what protocol.h says. */
void eb_robot_status(const struct eb_robot *r, uint8_t out[EB_STATUS_BYTES]);

#endif /* ELECTRONBOT_ROBOT_H_ */
