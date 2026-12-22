#include <math.h>
#include <string.h>

#include <zephyr/sys/util.h>

#include "life.h"

#define DROWSY_MS   (CONFIG_EB_LIFE_DROWSY_S * 1000U)
#define ASLEEP_MS   (DROWSY_MS + 60000U)
#define DARK_MS     (ASLEEP_MS + CONFIG_EB_LIFE_DARK_S * 1000U)

/* Its answer to each thing it notices, as the Studio's (ebstudio/reflexes.py). Left and
 * right are those of who stands in front of the robot, and so are the display's. */
static const struct reflex {
	enum eb_look look;
	uint16_t ms;            /* how long the expression stays */
	enum { ANYWHERE, THERE, ROUND } gaze;
	int8_t x, y;            /* THERE: the eyes go to this place, */
	int8_t way;             /* ROUND: or once round the display; 1 is clockwise */
} reflexes[EB_EVENTS] = {
	[EB_EVENT_UP] = { EB_LOOK_CURIOUS, 1500, THERE, 0, -1 },
	[EB_EVENT_DOWN] = { EB_LOOK_CURIOUS, 1500, THERE, 0, 1 },
	[EB_EVENT_LEFT] = { EB_LOOK_CURIOUS, 1500, THERE, -1, 0 },
	[EB_EVENT_RIGHT] = { EB_LOOK_CURIOUS, 1500, THERE, 1, 0 },
	[EB_EVENT_NEAR] = { EB_LOOK_SURPRISED, 1500, THERE },
	[EB_EVENT_AWAY] = { EB_LOOK_HAPPY, 1500, THERE },
	[EB_EVENT_CLOCKWISE] = { EB_LOOK_CURIOUS, 1700, ROUND, .way = 1 },
	[EB_EVENT_COUNTERCLOCKWISE] = { EB_LOOK_CURIOUS, 1700, ROUND, .way = -1 },
	[EB_EVENT_WAVE] = { EB_LOOK_HAPPY, 3300, THERE },
	[EB_EVENT_PICKED_UP] = { EB_LOOK_SURPRISED, 1200, THERE },
	[EB_EVENT_PUT_DOWN] = { EB_LOOK_HAPPY, 2200, THERE },
	[EB_EVENT_SHAKEN] = { EB_LOOK_DIZZY, 3600, ANYWHERE },
};

/* What it may feel like now and then, with nothing to answer to. */
static const enum eb_look whims[] = {
	EB_LOOK_HAPPY, EB_LOOK_CURIOUS, EB_LOOK_THINKING, EB_LOOK_WINK, EB_LOOK_EXCITED,
	EB_LOOK_SUSPICIOUS, EB_LOOK_TIRED, EB_LOOK_LISTENING,
};

static bool past(uint32_t now, uint32_t when)
{
	return (int32_t)(now - when) >= 0;
}

static uint32_t after(struct eb_life *l, uint32_t now, float low, float high)
{
	return now + (uint32_t)eb_face_random(&l->face, low, high);
}

void eb_life_start(struct eb_life *l, uint32_t now, uint32_t seed, const struct eb_life_senses *senses)
{
	memset(l, 0, sizeof(*l));
	eb_face_init(&l->face, now, seed);
	/* From closed eyes. */
	l->face.look = EB_LOOK_ASLEEP;
	eb_face_show(&l->face, EB_LOOK_NEUTRAL, now);
	l->count = senses->count;
	l->stirred = now;
	l->whim_until = now;
	l->next_whim = after(l, now, 15000, 40000);
	l->next_glance = now + 1000;
}

/* Where the eyes go in its answer, `since` ms after it began. */
static void look_there(struct eb_life *l, const struct reflex *r, uint32_t since)
{
	if (r->gaze == ROUND) {
		float turn = 6.2831853f * (since * 13U / r->ms) / 12.0f;

		eb_face_look(&l->face, r->way * sinf(turn), -cosf(turn));
	} else if (r->gaze == THERE) {
		eb_face_look(&l->face, r->x, r->y);
	}
}

void eb_life_update(struct eb_life *l, uint32_t now, const struct eb_life_senses *senses)
{
	const struct reflex *answer = &reflexes[l->event];
	enum eb_look look = EB_LOOK_NEUTRAL;
	uint32_t quiet;

	l->news = EB_EVENT_NONE;
	l->fancy = false;
	if (senses->count != l->count) {
		l->count = senses->count;
		l->event = l->news = senses->event;
		l->noticed = now;
		l->stirred = now;
		answer = &reflexes[l->event];
	} else if (senses->held || !senses->any) {
		/* With nothing to wake it up it does not fall asleep either. */
		l->stirred = now;
	}
	if (now - l->noticed >= answer->ms) {
		l->event = EB_EVENT_NONE;
	}
	quiet = now - l->stirred;
	l->dark = CONFIG_EB_LIFE_DARK_S != 0 && quiet >= DARK_MS;

	if (l->event != EB_EVENT_NONE) {
		look = answer->look;
		look_there(l, answer, now - l->noticed);
		l->whim_until = now;
	} else if (senses->held) {
		/* The eyes slide to whichever side is lower, as if they were loose. */
		look = EB_LOOK_CURIOUS;
		eb_face_look(&l->face, -1.6f * senses->accel[1], senses->accel[2] - 1.0f);
	} else if (quiet >= DROWSY_MS) {
		look = quiet >= ASLEEP_MS ? EB_LOOK_ASLEEP : EB_LOOK_SLEEPY;
		eb_face_look(&l->face, 0.0f, 0.0f);
	} else {
		if (past(now, l->next_whim)) {
			l->fancy = true;
			l->whim = whims[(int)eb_face_random(&l->face, 0, ARRAY_SIZE(whims))];
			l->whim_until = after(l, now, 1800, 3500);
			l->next_whim = after(l, l->whim_until, 15000, 50000);
		}
		if (!past(now, l->whim_until)) {
			look = l->whim;
		}
		if (past(now, l->next_glance)) {
			bool home = eb_face_random(&l->face, 0, 1) < 0.45f;

			eb_face_look(&l->face, home ? 0.0f : eb_face_random(&l->face, -0.8f, 0.8f),
				     home ? 0.0f : eb_face_random(&l->face, -0.4f, 0.4f));
			l->next_glance = after(l, now, 1200, 3800);
		}
	}
	eb_face_show(&l->face, look, now);
	eb_face_update(&l->face, now);
}
