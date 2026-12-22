/*
 * The six joints: the original firmware's joint table (Bsp/robot.h) and its
 * conversion between the model angle the host sends and the servo's own angle.
 */
#ifndef ELECTRONBOT_JOINTS_H_
#define ELECTRONBOT_JOINTS_H_

#include <stdbool.h>
#include <stdint.h>

#include "protocol.h"

struct eb_joint {
	const char *name;
	uint8_t i2c_addr;  /* 7-bit; the original wrote the 8-bit form, 2..12 */
	float servo_min;   /* range of the servo's own angle, in degrees */
	float servo_max;
	float model_min;   /* range of the angle the host sends, in degrees */
	float model_max;
	bool inverted;
	float speed;       /* top speed of the model angle, degrees per second */
};

/* Host order: j1 head, j2 left arm roll, j3 left arm pitch, j4 right arm roll,
 * j5 right arm pitch, j6 body. */
extern const struct eb_joint eb_joints[EB_JOINT_COUNT];

/* Model angle to servo angle, with the original's expression and operation
 * order, so the float result is the same as the original firmware's. */
float eb_joint_model_to_servo(const struct eb_joint *j, float model);

/* Servo angle to model angle (the inverse mapping). */
float eb_joint_servo_to_model(const struct eb_joint *j, float servo);

/* The original sends a set-point only when it falls inside the servo range;
 * out of range, the command is skipped and the servo keeps its position. */
bool eb_joint_servo_in_range(const struct eb_joint *j, float servo);

#endif /* ELECTRONBOT_JOINTS_H_ */
