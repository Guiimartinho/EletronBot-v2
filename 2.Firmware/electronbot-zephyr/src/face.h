/*
 * The robot's face, for when no program sends one: the expressions of the Studio
 * (3.Software/studio/ebstudio/faces.py), from the same numbers and with the same shapes.
 * Only the arithmetic: life.c says which expression, and solo.c shows it.
 *
 * An eye is a few numbers, so any expression turns into any other, and all of them can
 * blink, look somewhere and move a little by themselves.
 */
#ifndef ELECTRONBOT_FACE_H_
#define ELECTRONBOT_FACE_H_

#include <stdbool.h>
#include <stdint.h>

enum eb_look {
	EB_LOOK_NEUTRAL,
	EB_LOOK_EXCITED,
	EB_LOOK_SAD,
	EB_LOOK_ANGRY,
	EB_LOOK_SCARED,
	EB_LOOK_DISDAIN,
	EB_LOOK_HAPPY,
	EB_LOOK_SURPRISED,
	EB_LOOK_SLEEPY,
	EB_LOOK_ASLEEP,
	EB_LOOK_LOVE,
	EB_LOOK_WINK,
	EB_LOOK_CURIOUS,
	EB_LOOK_THINKING,
	EB_LOOK_LISTENING,
	EB_LOOK_SUSPICIOUS,
	EB_LOOK_TIRED,
	EB_LOOK_DIZZY,
	EB_LOOKS
};

/* One eye, in pixels and degrees. */
struct eb_eye {
	float x, y;             /* from its home: outwards is negative, down is positive */
	float w, h;             /* half its width and half its height */
	float oval;             /* 1: an ellipse, 0: a box with round corners */
	float tilt;             /* clockwise */
	float top, top_tilt;    /* how much of its top is cut off; negative: nothing */
	float low, low_tilt;    /* the same from below, */
	float bow;              /* and how much that cut rises in the middle */
};

struct eb_eyes {
	struct eb_eye eye[2];   /* the display's left and right */
	float color[3];
	float heart;            /* 1: they are hearts */
};

/* Something on the display. */
struct eb_shape {
	uint8_t kind;
	uint8_t color[3];
	uint16_t opacity;                       /* 0 to 256 */
	int16_t x0, y0, x1, y1;                 /* it is inside this box */
	float x, y;                             /* its middle */
	union {
		struct {
			float w, h, oval, heart;
			float cos, sin;         /* of its tilt */
			float rounding;         /* of the corners that the cuts make */
			struct {
				bool on;
				float edge, tan, cos, bow;
			} cut[2];
		} eye;
		struct {
			float size, bar;        /* half its side, and half its line */
		} letter;
		struct {
			float phase;
			int side;
		} spiral;
		float radius;                   /* of a tear, or of a dot */
	};
};

#define EB_FACE_SHAPES  5

struct eb_face {
	enum eb_look look;
	uint32_t since;                         /* when it came */
	struct eb_eyes before;                  /* and what there was then */
	float look_at[2], gaze[2];              /* -1 to 1: where the eyes go, and where they are */
	uint32_t last;
	uint32_t blinked, next_blink;
	uint32_t seed;

	/* What there is now, and the rows it takes: from `top` to the one before `bottom`. */
	struct eb_shape shapes[EB_FACE_SHAPES];
	int count, top, bottom;
};

/* A neutral face. All times are in milliseconds, from any clock. */
void eb_face_init(struct eb_face *f, uint32_t now, uint32_t seed);

/* Change to another expression. */
void eb_face_show(struct eb_face *f, enum eb_look look, uint32_t now);

/* Where the eyes look: -1 to 1 each, from the display's left to its right and from up to
 * down. */
void eb_face_look(struct eb_face *f, float x, float y);

/* Work out what it looks like now. */
void eb_face_update(struct eb_face *f, uint32_t now);

/* Draw some rows of that: 240 pixels each, R, G, B. */
void eb_face_draw(const struct eb_face *f, int row, int rows, uint8_t *rgb);

/* A random number from `low` to `high`. */
float eb_face_random(struct eb_face *f, float low, float high);

/* The Studio's name for it, such as "happy". */
const char *eb_look_name(enum eb_look look);

#endif /* ELECTRONBOT_FACE_H_ */
