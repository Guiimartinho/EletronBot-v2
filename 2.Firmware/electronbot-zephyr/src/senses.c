/*
 * What the robot notices (see senses.h). The numbers are choices, tested against made-up
 * movements (tests/senses); `eb senses` on the shell shows what the sensors say, to tune
 * them on the robot.
 */
#include <math.h>
#include <string.h>

#include "senses.h"

const char *eb_senses_name(enum eb_event event)
{
	static const char *const names[EB_EVENTS] = {
		"nothing", "up", "down", "left", "right", "near", "away", "clockwise",
		"counterclockwise", "wave", "picked_up", "put_down", "shaken",
	};

	return names[event];
}

/* ------------------------------------------------------------- the hand */

/* The sensor's flags (zephyr/drivers/sensor/paj7620.h), which are in the order of our events. */
#define SIDES       0x000f      /* up, down, left, right */
#define NEAR_AWAY   0x0030
#define CIRCLES     0x00c0
#define WAVE        0x0100

#define MORE_MS     350         /* a hand that has only begun does more within this */
#define DEAF_MS     600         /* after a gesture, the hand goes back */
#define ITSELF_MS   400         /* and what the robot itself moved comes to rest */
#define WAVE_PASSES 3           /* to and fro so many times is a wave, too */

static enum eb_event happened(struct eb_senses *s, enum eb_event event)
{
	s->event = event;
	s->count = (s->count + 1) & 0x0f;
	return event;
}

static enum eb_event first_of(uint16_t flags)
{
	for (int bit = 0; bit < 9; bit++) {
		if ((flags & (1U << bit)) != 0) {
			return (enum eb_event)(EB_EVENT_UP + bit);
		}
	}
	return EB_EVENT_NONE;
}

static bool before(uint32_t now, uint32_t then)
{
	return (int32_t)(now - then) < 0;
}

enum eb_event eb_senses_hand(struct eb_senses *s, uint16_t flags, uint32_t now, bool itself)
{
	enum eb_event event;

	if (itself) {
		s->seen = 0;
		s->passes = 0;
		s->deaf_until = now + ITSELF_MS;
		return EB_EVENT_NONE;
	}
	if (before(now, s->deaf_until) && (flags & WAVE) == 0) {
		return EB_EVENT_NONE;
	}
	if (flags != 0) {
		if ((flags & SIDES) != 0 && s->passes++ == 0) {
			s->side = first_of(flags & SIDES);
		}
		s->seen |= flags;
		s->latest = now;
	}
	if (s->seen == 0) {
		return EB_EVENT_NONE;
	}
	if ((s->seen & WAVE) != 0 || s->passes >= WAVE_PASSES) {
		event = EB_EVENT_WAVE;
	} else if ((s->seen & CIRCLES) != 0) {
		event = first_of(s->seen & CIRCLES);
	} else if (now - s->latest < MORE_MS) {
		return EB_EVENT_NONE;
	} else {
		event = (s->seen & NEAR_AWAY) != 0 ? first_of(s->seen & NEAR_AWAY) : s->side;
	}
	s->seen = 0;
	s->passes = 0;
	s->deaf_until = now + DEAF_MS;
	return happened(s, event);
}

/* ------------------------------------------------------------- the body */

#define GRAVITY_MS  250.0f      /* what is quicker than this is not gravity */
#define MEAN_MS     200.0f
#define SWING_MS    500.0f

#define STILL_RATE  0.8f        /* degrees/s: no hand is this still */
#define STILL_JOLT  0.03f       /* g */
#define STILL_FOR   600

#define LEAN_RATE   8.0f        /* degrees/s, to a side: a hand leans it this fast... */
#define LEAN_MOVING 40.0f       /* ...or this, if its own joints are shaking it */
#define LEAN_FOR    350
#define LEAK        0.1f        /* of a turn about the vertical, which the sensor's errors
				 * show as leaning */
#define TILT_COS    0.966f      /* 15 degrees from how it was */
#define TILT_FOR    400

#define SETTLED_RATE 12.0f      /* put down in the middle of a dance */
#define SETTLED_FOR 1500

#define PUSH        0.7f        /* g */
#define PUSHES      5
#define PUSH_AGAIN  40          /* a knock rings faster than a hand can shake */
#define PUSH_WAIT   400

static float dot(const float a[3], const float b[3])
{
	return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

static float length(const float a[3])
{
	return sqrtf(dot(a, a));
}

/* `mean` moves towards `value`: what lasts `tau` ms counts for more than half. */
static void follow(float *mean, float value, float ms, float tau)
{
	*mean += (value - *mean) * ms / (tau + ms);
}

static uint32_t lasts(bool is, uint32_t so_far, uint32_t ms)
{
	return is ? so_far + ms : 0;
}

/* How fast it leans: the rate, without the turn about the vertical and what that leaks. */
static float leaning(const struct eb_senses *s, const float rate[3])
{
	float w[3];
	float size = length(s->gravity);
	float about;

	for (int i = 0; i < 3; i++) {
		w[i] = rate[i] - s->error[i];
	}
	about = size > 0.1f ? fabsf(dot(w, s->gravity)) / size : 0.0f;
	return fmaxf(sqrtf(fmaxf(dot(w, w) - about * about, 0.0f)) - LEAK * about, 0.0f);
}

/* Pushes, each against the one before. */
static bool shaken(struct eb_senses *s, const float quick[3], uint32_t now)
{
	if (s->pushes > 0 && now - s->pushed > PUSH_WAIT) {
		s->pushes = 0;
		s->shaking = false;
	}
	if (length(quick) > PUSH && (s->pushes == 0 || (dot(quick, s->push) < 0.0f &&
							now - s->pushed >= PUSH_AGAIN))) {
		memcpy(s->push, quick, sizeof(s->push));
		s->pushed = now;
		s->pushes = s->pushes < 255 ? s->pushes + 1 : 255;
	}
	if (s->pushes >= PUSHES && !s->shaking) {
		s->shaking = true;
		return true;
	}
	return false;
}

enum eb_event eb_senses_body(struct eb_senses *s, const float accel[3], const float rate[3],
			     uint32_t now, bool moving)
{
	float quick[3], change[3];
	float lean, ms;
	uint32_t step;
	bool tilted;

	if (s->at == 0) {
		memcpy(s->gravity, accel, sizeof(s->gravity));
		memcpy(s->turning, rate, sizeof(s->turning));
		s->restless = STILL_RATE;
		s->at = now | 1;
		return EB_EVENT_NONE;
	}
	step = now - s->at;
	step = step > 100 ? 100 : step;
	ms = (float)step;
	s->at = now | 1;

	for (int i = 0; i < 3; i++) {
		quick[i] = accel[i] - s->gravity[i];
		change[i] = rate[i] - s->turning[i];
		follow(&s->gravity[i], accel[i], ms, GRAVITY_MS);
		follow(&s->turning[i], rate[i], ms, MEAN_MS);
	}
	follow(&s->jolt, length(quick), ms, MEAN_MS);
	follow(&s->restless, length(change), ms, MEAN_MS);

	if (shaken(s, quick, now)) {
		s->held = true;
		s->still_ms = s->settled_ms = 0;
		return happened(s, EB_EVENT_SHAKEN);
	}

	/* On something that does not move: this is how it stands, and what the sensor
	 * says of its rate is its error. */
	s->still_ms = lasts(s->restless < STILL_RATE && s->jolt < STILL_JOLT, s->still_ms, step);
	if (s->still_ms >= STILL_FOR) {
		memcpy(s->upright, s->gravity, sizeof(s->upright));
		memcpy(s->error, s->turning, sizeof(s->error));
		s->rested = true;
		s->swing = 0.0f;
		s->leaning_ms = s->tilted_ms = 0;
		if (s->held) {
			s->held = false;
			return happened(s, EB_EVENT_PUT_DOWN);
		}
		return EB_EVENT_NONE;
	}
	if (!s->rested) {
		return EB_EVENT_NONE;
	}

	lean = leaning(s, rate);
	follow(&s->swing, lean, ms, SWING_MS);
	tilted = dot(s->gravity, s->upright) < TILT_COS * length(s->gravity) * length(s->upright);
	if (s->held) {
		/* A robot that dances is never still: it is enough that it stands as before. */
		s->settled_ms = lasts(moving && !tilted && s->swing < SETTLED_RATE, s->settled_ms, step);
		if (s->settled_ms >= SETTLED_FOR) {
			s->held = false;
			s->leaning_ms = s->tilted_ms = 0;
			return happened(s, EB_EVENT_PUT_DOWN);
		}
		return EB_EVENT_NONE;
	}

	/* A knock on the table is over at once; a hand goes on. */
	if (lean > (moving ? LEAN_MOVING : LEAN_RATE)) {
		s->leaning_ms += step;
	} else {
		s->leaning_ms -= s->leaning_ms < step ? s->leaning_ms : step;
	}
	s->tilted_ms = lasts(tilted, s->tilted_ms, step);
	if (s->leaning_ms >= LEAN_FOR || s->tilted_ms >= TILT_FOR) {
		s->held = true;
		s->settled_ms = 0;
		return happened(s, EB_EVENT_PICKED_UP);
	}
	return EB_EVENT_NONE;
}
