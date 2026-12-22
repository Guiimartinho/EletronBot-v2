/*
 * What keeps the robot from harming itself, between the host's set-points and
 * the servos. The original firmware passes the set-points straight on.
 *
 *  - Each joint has a top speed (joints.c), so a far set-point does not make
 *    it jump.
 *  - An arm raised beside the head stays open. In the CAD model, a closed one
 *    reaches the head above about 135 degrees of pitch (clearance table:
 *    4.CAD-Model/STATUS.md). So the arm opens before it goes up there, and
 *    closes only after it is down.
 *  - A joint that something blocks stops pushing: it stays where it is until
 *    the host sends it somewhere else.
 *
 * Angles are the host's (model) angles, in degrees. The Studio follows the
 * same rules on the PC (3.Software/studio/ebstudio/joints.py).
 */
#ifndef ELECTRONBOT_MOTION_H_
#define ELECTRONBOT_MOTION_H_

#include <stdbool.h>
#include <stdint.h>

#include "protocol.h"

struct eb_motion {
	float at[EB_JOINT_COUNT];       /* where each joint is told to be */
	float gave_up[EB_JOINT_COUNT];  /* the set-point a blocked joint left */
	uint32_t away_ms[EB_JOINT_COUNT]; /* how long it has not been where told */
	uint8_t blocked;                /* a bit per joint */
};

/* How open (roll) an arm has to be at this pitch, and how high (pitch) an arm
 * this open may be. */
float eb_arm_min_roll(float pitch);
float eb_arm_max_pitch(float roll);

/* The joint is there: nothing to move from anywhere else. */
void eb_motion_place(struct eb_motion *m, int joint, float angle);

/* Move `at` towards `goal`, as far as `ms` milliseconds allow. Returns whether
 * some joint has not arrived. */
bool eb_motion_step(struct eb_motion *m, const float goal[EB_JOINT_COUNT], uint32_t ms);

/* What the servo of `joint` measured `ms` after the time before: `error` is how
 * far it is from where it was told to be, in the servo's own degrees, and
 * `angle` where the joint is. A joint far away for CONFIG_EB_BLOCKED_MS is
 * blocked, and stays at `angle`: then it returns true, once. */
bool eb_motion_measured(struct eb_motion *m, int joint, float goal, float error, float angle,
			uint32_t ms);

#endif /* ELECTRONBOT_MOTION_H_ */
