/*
 * What the robot does by itself, with no program on the PC: it opens its eyes, blinks, looks
 * around, answers to what it notices (senses.h), has a whim now and then, and falls asleep
 * when nothing happens for long. Only its face: no program, no movement, so the joints stay
 * free for a hand.
 *
 * Only the decisions: solo.c gives them the time and the sensors, and shows the face.
 */
#ifndef ELECTRONBOT_LIFE_H_
#define ELECTRONBOT_LIFE_H_

#include <stdbool.h>
#include <stdint.h>

#include "face.h"
#include "senses.h"

/* What the sensors say. */
struct eb_life_senses {
	bool any;               /* at least one of them answers */
	bool held;
	float accel[3];         /* forwards, to its left, up (g) */
	enum eb_event event;    /* the last thing it noticed, */
	uint8_t count;          /* and one more with each */
};

struct eb_life {
	struct eb_face face;
	uint8_t count;          /* of the last thing it answered to */
	enum eb_event event;    /* its answer under way is to this, */
	uint32_t noticed;       /* since then */
	uint32_t stirred;       /* when something last happened around it */
	enum eb_event news;     /* what it has just noticed, in this very update */
	bool fancy;             /* a whim begins in this update */
	enum eb_look whim;
	uint32_t whim_until, next_whim;
	uint32_t next_glance;
	bool dark;              /* it sleeps so deeply that the display can go off */
};

/* It opens its eyes. `senses`: as they are now, so what happened before is not news. */
void eb_life_start(struct eb_life *l, uint32_t now, uint32_t seed, const struct eb_life_senses *senses);

/* What it does now: this updates `face`. Call it for every picture. */
void eb_life_update(struct eb_life *l, uint32_t now, const struct eb_life_senses *senses);

#endif /* ELECTRONBOT_LIFE_H_ */
