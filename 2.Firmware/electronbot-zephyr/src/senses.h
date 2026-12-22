/*
 * What the robot notices: a hand in front of its chest, and being lifted, put down
 * or shaken. Only the arithmetic: sensors.c reads the chips.
 *
 *  - Hands. The gesture sensor names them by itself, but it also reports the
 *    beginning of a longer gesture as a short one: a hand that comes near, or
 *    waves, first passes to a side. So a short one waits a moment.
 *  - Lifted. On a table the robot only turns about the vertical, with its own
 *    waist. In a hand it also leans to all sides, all the time.
 *  - Put down. A hand never holds it as still as a table does.
 *  - Shaken. The acceleration goes back and forth, hard, several times.
 *
 * Accelerations are in g and rates in degrees per second, in the robot's own axes:
 * forwards, to its left, up. Standing still, the acceleration is 0, 0, 1.
 */
#ifndef ELECTRONBOT_SENSES_H_
#define ELECTRONBOT_SENSES_H_

#include <stdbool.h>
#include <stdint.h>

/* The numbers go to the host (protocol.h). */
enum eb_event {
	EB_EVENT_NONE,
	/* A hand in front of the chest; left and right are those of who stands there. */
	EB_EVENT_UP,
	EB_EVENT_DOWN,
	EB_EVENT_LEFT,
	EB_EVENT_RIGHT,
	EB_EVENT_NEAR,
	EB_EVENT_AWAY,
	EB_EVENT_CLOCKWISE,
	EB_EVENT_COUNTERCLOCKWISE,
	EB_EVENT_WAVE,
	/* The whole robot. */
	EB_EVENT_PICKED_UP,
	EB_EVENT_PUT_DOWN,
	EB_EVENT_SHAKEN,
	EB_EVENTS
};

/* As in the host SDK (eb_event_name()): "wave", "picked_up"; "nothing" for EB_EVENT_NONE. */
const char *eb_senses_name(enum eb_event event);

struct eb_senses {
	enum eb_event event;    /* the last one */
	uint8_t count;          /* one more with each, from 15 back to 0 */
	bool held;              /* somebody has it in their hands */

	/* The hand. */
	uint16_t seen;          /* what the sensor reported since `first` */
	uint8_t passes;         /* how many times it passed to some side */
	enum eb_event side;     /* the first of them */
	uint32_t latest;        /* when it last reported something */
	uint32_t deaf_until;

	/* The body. */
	uint32_t at;            /* when it was last measured; 0: never */
	float gravity[3];       /* the acceleration without what is quick */
	float turning[3];       /* the mean rate: at rest, the sensor's own error */
	float error[3];         /* that, when it last was at rest */
	float upright[3];       /* the gravity then */
	bool rested;            /* it has been at rest since it started */
	float restless;         /* how much the rate changes */
	float jolt;             /* how much the acceleration does */
	float swing;            /* how fast it leans to some side */
	uint32_t still_ms, leaning_ms, tilted_ms, settled_ms;
	float push[3];          /* shaking: the last push, */
	uint8_t pushes;         /* how many there were, each against the one before, */
	uint32_t pushed;        /* and when that was */
	bool shaking;
};

/* The gesture sensor's flags (PAJ7620_FLAG_GES_*, 0 for nothing new) at `now` (ms).
 * `itself`: the robot's own arms or waist are moving, and it may be them. */
enum eb_event eb_senses_hand(struct eb_senses *s, uint16_t flags, uint32_t now, bool itself);

/* The motion sensor's measurements at `now`. `moving`: the robot's joints are, and
 * they shake it a little. */
enum eb_event eb_senses_body(struct eb_senses *s, const float accel[3], const float rate[3],
			     uint32_t now, bool moving);

#endif /* ELECTRONBOT_SENSES_H_ */
