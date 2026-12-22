/*
 * Speeds, raised arms and blocked joints (see motion.h). No calls to the
 * operating system: the tests run it with any time they like.
 */
#include <math.h>

#include <zephyr/sys/util.h>

#include "joints.h"
#include "motion.h"

/* The arm opens from 0 to OPEN degrees of roll while its pitch goes from
 * RAISING to RAISED. */
#define RAISING 125.0f
#define RAISED  135.0f
#define OPEN    15.0f

/* A joint is away from where it was told when its servo is this many degrees
 * off, or this share of its range: the arms' roll servos turn only 8 and 12. */
#define AWAY_DEGREES 10.0f
#define AWAY_SHARE   0.4f

/* A blocked joint tries again when its set-point moves by more than this. */
#define NEW_GOAL 1.0f

static const struct {
	uint8_t roll;
	uint8_t pitch;
} arms[] = { { 1, 2 }, { 3, 4 } };

float eb_arm_min_roll(float pitch)
{
	return OPEN * CLAMP((pitch - RAISING) / (RAISED - RAISING), 0.0f, 1.0f);
}

float eb_arm_max_pitch(float roll)
{
	return roll >= OPEN ? eb_joints[arms[0].pitch].model_max :
	       RAISING + (RAISED - RAISING) * MAX(roll, 0.0f) / OPEN;
}

void eb_motion_place(struct eb_motion *m, int joint, float angle)
{
	const struct eb_joint *j = &eb_joints[joint];

	m->at[joint] = CLAMP(angle, j->model_min, j->model_max);
	m->away_ms[joint] = 0;
	m->blocked &= ~BIT(joint);
}

bool eb_motion_step(struct eb_motion *m, const float goal[EB_JOINT_COUNT], uint32_t ms)
{
	float to[EB_JOINT_COUNT];
	bool moving = false;

	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		to[j] = goal[j];
		if ((m->blocked & BIT(j)) != 0) {
			if (fabsf(goal[j] - m->gave_up[j]) > NEW_GOAL) {
				m->blocked &= ~BIT(j);
				m->away_ms[j] = 0;
			} else {
				to[j] = m->at[j];
			}
		}
	}
	for (size_t i = 0; i < ARRAY_SIZE(arms); i++) {
		int roll = arms[i].roll, pitch = arms[i].pitch;

		to[roll] = MAX(to[roll], eb_arm_min_roll(MAX(to[pitch], m->at[pitch])));
		to[pitch] = MIN(to[pitch], eb_arm_max_pitch(m->at[roll]));
	}
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		float most = eb_joints[j].speed * (float)ms / 1000.0f;

		m->at[j] += CLAMP(to[j] - m->at[j], -most, most);
		moving = moving || fabsf(to[j] - m->at[j]) > 0.01f;
	}
	for (size_t i = 0; i < ARRAY_SIZE(arms); i++) {
		m->at[arms[i].roll] = MAX(m->at[arms[i].roll],
					  eb_arm_min_roll(m->at[arms[i].pitch]));
	}
	return moving;
}

bool eb_motion_measured(struct eb_motion *m, int joint, float goal, float error, float angle,
			uint32_t ms)
{
	const struct eb_joint *j = &eb_joints[joint];
	float away = MIN(AWAY_DEGREES, AWAY_SHARE * (j->servo_max - j->servo_min));

	if (CONFIG_EB_BLOCKED_MS == 0 || !(fabsf(error) > away)) {
		m->away_ms[joint] = 0;
		return false;
	}
	m->away_ms[joint] += ms;
	if (m->away_ms[joint] < CONFIG_EB_BLOCKED_MS) {
		return false;
	}
	eb_motion_place(m, joint, angle);
	m->gave_up[joint] = goal;
	m->blocked |= BIT(joint);
	return true;
}
