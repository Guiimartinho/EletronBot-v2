/*
 * Drawing the expressions.
 *
 * Each shape is a function that says how far a point is from its edge, as in the Studio,
 * where numpy asks it for every pixel. Here a row asks it only close to the edge: far from
 * it, the distance also says how many of the next pixels must look the same.
 *
 * The numbers are the Studio's. tests/life compares what both of them draw.
 */
#include <math.h>
#include <string.h>

#include <zephyr/sys/util.h>

#include "face.h"
#include "protocol.h"

#define PI 3.14159265f

#define HOME_X      49.0f       /* the eyes' centres: this far from the middle, */
#define HOME_Y      121.0f      /* and this low */
#define GAZE_X      24.0f       /* how far they go when they look all the way */
#define GAZE_Y      18.0f
#define GAZE_S      0.06f       /* and how long that takes */
#define CHANGE_MS   320         /* from one expression to the next */
#define BLINK_MS    170         /* closing and opening */

#define SPIRAL_R    37.0f       /* its size, */
#define SPIRAL_STEP 15.0f       /* from one turn to the next, */
#define SPIRAL_HALF 3.3f        /* and half its line */

enum kind {
	SHAPE_EYE,
	SHAPE_TEAR,
	SHAPE_DOT,
	SHAPE_LETTER,
	SHAPE_SPIRAL,
};

enum extra {
	EXTRA_NONE,
	EXTRA_TEAR,
	EXTRA_DOTS,
	EXTRA_ZZZ,
	EXTRA_SPIRAL,
};

#define WHITE { 255.0f, 255.0f, 255.0f }

static const struct eb_eye disdain_right = { 14, 18, 41, 38, 1, 0, 38, -9, -20, 0, 0 };
static const struct eb_eye wink_right = { 0, 0, 38, 38, 1, 0, -20, 0, -20, 0, 0 };
static const struct eb_eye curious_right = { 0, -8, 43, 45, 1, 0, -20, 0, -20, 0, 0 };

static const struct look {
	const char *name;
	struct eb_eye eye;              /* the display's left one. The other is its mirror, */
	const struct eb_eye *other;     /* unless it is this */
	float color[3];
	float heart;
	enum extra extra;
	bool blinks;
	float gaze;                     /* how much the eyes follow what it looks at */
} looks[EB_LOOKS] = {
	/*                       x    y   w   h  oval  tilt  top      low       bow */
	[EB_LOOK_NEUTRAL] = { "neutral",
		{ 0, 0, 38, 38, 1, 0, -20, 0, -20, 0, 0 },
		NULL, WHITE, 0, EXTRA_NONE, true, 1.0f },
	[EB_LOOK_EXCITED] = { "excited",
		{ 0, -8, 38, 34, 1, 0, -20, 0, 17, 0, 8 },
		NULL, WHITE, 0, EXTRA_NONE, false, 0.5f },
	[EB_LOOK_SAD] = { "sad",
		{ 0, 12, 38, 13, 0, -13, -20, 0, -20, 0, 0 },
		NULL, WHITE, 0, EXTRA_TEAR, true, 0.5f },
	[EB_LOOK_ANGRY] = { "angry",
		{ 0, 18, 44, 30, 0.15f, 0, 25, 27, 3, 5, 0 },
		NULL, WHITE, 0, EXTRA_NONE, false, 0.4f },
	[EB_LOOK_SCARED] = { "scared",
		{ 0, -14, 28, 48, 1, 14, -20, 0, -20, 0, 0 },
		NULL, WHITE, 0, EXTRA_NONE, false, 0.6f },
	[EB_LOOK_DISDAIN] = { "disdain",
		{ 14, 26, 34, 30, 1, 0, 32, -7, -20, 0, 0 },
		&disdain_right, WHITE, 0, EXTRA_NONE, true, 0.2f },
	[EB_LOOK_HAPPY] = { "happy",
		{ 0, 4, 38, 36, 1, 0, -20, 0, 40, 0, 26 },
		NULL, WHITE, 0, EXTRA_NONE, true, 0.6f },
	[EB_LOOK_SURPRISED] = { "surprised",
		{ 0, -6, 45, 47, 1, 0, -20, 0, -20, 0, 0 },
		NULL, WHITE, 0, EXTRA_NONE, false, 1.0f },
	[EB_LOOK_SLEEPY] = { "sleepy",
		{ 0, 14, 38, 30, 1, 0, 36, 0, -20, 0, 0 },
		NULL, WHITE, 0, EXTRA_ZZZ, false, 0.2f },
	[EB_LOOK_ASLEEP] = { "asleep",
		{ 0, 18, 38, 5, 0, 0, -20, 0, -20, 0, 0 },
		NULL, WHITE, 0, EXTRA_ZZZ, false, 0.0f },
	[EB_LOOK_LOVE] = { "love",
		{ 0, 0, 42, 40, 1, 0, -20, 0, -20, 0, 0 },
		NULL, { 255.0f, 84.0f, 118.0f }, 1, EXTRA_NONE, false, 0.5f },
	[EB_LOOK_WINK] = { "wink",
		{ 0, 4, 38, 36, 1, 0, -20, 0, 40, 0, 26 },
		&wink_right, WHITE, 0, EXTRA_NONE, true, 0.6f },
	[EB_LOOK_CURIOUS] = { "curious",
		{ 0, 6, 32, 30, 1, 0, -20, 0, -20, 0, 0 },
		&curious_right, WHITE, 0, EXTRA_NONE, true, 1.0f },
	[EB_LOOK_THINKING] = { "thinking",
		{ 6, -26, 30, 29, 1, 0, -20, 0, -20, 0, 0 },
		NULL, WHITE, 0, EXTRA_DOTS, true, 0.2f },
	[EB_LOOK_LISTENING] = { "listening",
		{ 0, -4, 41, 43, 1, 0, -20, 0, -20, 0, 0 },
		NULL, WHITE, 0, EXTRA_NONE, true, 1.0f },
	[EB_LOOK_SUSPICIOUS] = { "suspicious",
		{ 0, 4, 42, 30, 1, 0, 20, 6, 16, 0, 0 },
		NULL, WHITE, 0, EXTRA_NONE, true, 1.0f },
	[EB_LOOK_TIRED] = { "tired",
		{ 0, 12, 38, 32, 1, 0, 30, -9, -20, 0, 0 },
		NULL, WHITE, 0, EXTRA_NONE, true, 0.5f },
	[EB_LOOK_DIZZY] = { "dizzy",
		{ 0, 0, 43, 43, 1, 0, -20, 0, -20, 0, 0 },
		NULL, WHITE, 0, EXTRA_SPIRAL, false, 0.0f },
};

const char *eb_look_name(enum eb_look look)
{
	return looks[look].name;
}

static float square(float x)
{
	return x * x;
}

static float length(float x, float y)
{
	return sqrtf(x * x + y * y);
}

static float ease(float u)
{
	u = CLAMP(u, 0.0f, 1.0f);
	return u * u * (3.0f - 2.0f * u);
}

/* ------------------------------------------------------------- the distances */

/* From a segment of the letter, to its line's edge. */
static float segment(float x, float y, float ax, float ay, float bx, float by, float half)
{
	float ux = bx - ax, uy = by - ay;
	float t = CLAMP(((x - ax) * ux + (y - ay) * uy) / (ux * ux + uy * uy), 0.0f, 1.0f);

	return length(x - ax - t * ux, y - ay - t * uy) - half;
}

/* A heart `size` pixels to each side of (0, 0): two round lobes over a square corner. */
static float heart(float x, float y, float size)
{
	float s = size / 0.6036f;       /* the heart of side 1 is this wide, and its tip is at 0 */
	float px = fabsf(x) / s, py = 0.56f - y / s;

	if (px + py > 1.0f) {
		return s * (length(px - 0.25f, py - 0.75f) - 0.35355339f);
	}

	float along = 0.5f * MAX(px + py, 0.0f);
	float side = MIN(length(px, py - 1.0f), length(px - along, py - along));

	return px > py ? s * side : px < py ? -s * side : 0.0f;
}

static float eye_distance(const struct eb_shape *s, float x, float y)
{
	float w = s->eye.w, h = s->eye.h, r = MIN(w, h);
	float dx = x - s->x, dy = y - s->y;
	float px = dx * s->eye.cos + dy * s->eye.sin, py = dy * s->eye.cos - dx * s->eye.sin;
	float d = 0.0f;

	if (s->eye.oval < 1.0f) {
		float qx = fabsf(px) - (w - r), qy = fabsf(py) - (h - r);

		d = length(MAX(qx, 0.0f), MAX(qy, 0.0f)) + MIN(MAX(qx, qy), 0.0f) - r;
	}
	if (s->eye.oval > 0.0f) {
		float ax = px / w, ay = py / h;
		float k0 = length(ax, ay);
		float k1 = MAX(length(ax / w, ay / h), 1e-6f);

		d += s->eye.oval * (MAX(k0 * (k0 - 1.0f) / k1, -r) - d);
	}
	if (s->eye.heart > 0.0f) {
		d += s->eye.heart * (heart(dx, dy, w) - d);
	}
	for (int i = 0; i < 2; i++) {
		float sign = i == 0 ? 1.0f : -1.0f;
		float edge = s->eye.cut[i].edge;
		float round = s->eye.rounding;
		float line;

		if (!s->eye.cut[i].on) {
			continue;
		}
		edge += s->eye.cut[i].bow * MIN(square(dx / w), 1.5f);
		line = (edge + dx * s->eye.cut[i].tan - dy) * s->eye.cut[i].cos * sign;
		/* Inside both, with the corner between them rounded. */
		d = MIN(MAX(d, line), -round) + length(MAX(d + round, 0.0f), MAX(line + round, 0.0f));
	}
	return d;
}

/* How far (x, y) is from the shape's edge, in pixels, more or less; inside it is negative. */
static float distance(const struct eb_shape *s, float x, float y)
{
	float dx = x - s->x, dy = y - s->y;

	switch (s->kind) {
	case SHAPE_TEAR: {
		float r = s->radius;
		float up = CLAMP(-dy / (2.3f * r + 1e-6f), 0.0f, 1.0f);

		return length(dx, MAX(dy, 0.0f)) - r * (1.0f - up) * sqrtf(1.0f + 1.2f * up);
	}
	case SHAPE_DOT:
		return length(dx, dy) - s->radius;
	case SHAPE_LETTER: {
		float a = s->letter.size, half = s->letter.bar;

		return MIN(MIN(segment(dx, dy, -a, -a, a, -a, half), segment(dx, dy, a, -a, -a, a, half)),
			   segment(dx, dy, -a, a, a, a, half));
	}
	case SHAPE_SPIRAL: {
		float out = length(dx, dy);
		float turns = out / SPIRAL_STEP - s->spiral.phase -
			      s->spiral.side * atan2f(dy, dx) / (2.0f * PI);

		turns -= floorf(turns);
		return MAX(fabsf(turns - 0.5f) * SPIRAL_STEP - SPIRAL_HALF, out - SPIRAL_R);
	}
	default:
		return eye_distance(s, x, y);
	}
}

/* ------------------------------------------------------------------ a row */

static void paint(uint8_t *px, int count, const uint8_t color[3], int cover)
{
	for (; count > 0; count--) {
		for (int i = 0; i < 3; i++) {
			px[i] += ((color[i] - px[i]) * cover + 128) >> 8;
		}
		px += 3;
	}
}

static void draw_row(const struct eb_shape *s, int y, uint8_t *row)
{
	/* Along a row the distance changes by less than 2 for each pixel, but close to the
	 * middle of a spiral. */
	float reach = s->kind == SHAPE_SPIRAL ? 0.0f : 0.5f;

	for (int x = s->x0; x < s->x1;) {
		float d = distance(s, x + 0.5f, y + 0.5f);
		int same = 1;

		if (fabsf(d) > 0.5f) {
			same = MIN(1 + (int)(reach * (fabsf(d) - 0.5f)), s->x1 - x);
		}
		if (d < 0.5f) {
			paint(row + 3 * x, same, s->color,
			      (int)(MIN(0.5f - d, 1.0f) * s->opacity + 0.5f));
		}
		x += same;
	}
}

void eb_face_draw(const struct eb_face *f, int row, int rows, uint8_t *rgb)
{
	memset(rgb, 0, (size_t)rows * EB_LCD_W * EB_BYTES_PER_PIXEL);
	for (int y = row; y < row + rows; y++) {
		for (int i = 0; i < f->count; i++) {
			const struct eb_shape *s = &f->shapes[i];

			if (y >= s->y0 && y < s->y1) {
				draw_row(s, y, rgb);
			}
		}
		rgb += EB_LCD_W * EB_BYTES_PER_PIXEL;
	}
}

/* ------------------------------------------------------- the face over time */

float eb_face_random(struct eb_face *f, float low, float high)
{
	/* Marsaglia's xorshift32 */
	f->seed ^= f->seed << 13;
	f->seed ^= f->seed >> 17;
	f->seed ^= f->seed << 5;
	return low + (high - low) * (float)(f->seed >> 8) / 16777216.0f;
}

static struct eb_eye mirrored(struct eb_eye e)
{
	e.x = -e.x;
	e.tilt = -e.tilt;
	e.top_tilt = -e.top_tilt;
	e.low_tilt = -e.low_tilt;
	return e;
}

/* The eyes at `now`, maybe on their way from one expression to the next. */
static struct eb_eyes eyes_at(const struct eb_face *f, uint32_t now)
{
	const struct look *l = &looks[f->look];
	struct eb_eyes eyes = {
		.eye = { l->eye, l->other != NULL ? *l->other : mirrored(l->eye) },
		.color = { l->color[0], l->color[1], l->color[2] },
		.heart = l->heart,
	};
	float u = ease((float)(now - f->since) / CHANGE_MS);
	const float *from = (const float *)&f->before;
	float *to = (float *)&eyes;

	BUILD_ASSERT(sizeof(eyes) == 26 * sizeof(float));
	for (size_t i = 0; i < sizeof(eyes) / sizeof(float); i++) {
		to[i] = from[i] + (to[i] - from[i]) * u;
	}
	return eyes;
}

void eb_face_init(struct eb_face *f, uint32_t now, uint32_t seed)
{
	memset(f, 0, sizeof(*f));
	f->seed = seed != 0 ? seed : 1;
	f->since = now - CHANGE_MS;
	f->before = (struct eb_eyes){ .eye = { looks[EB_LOOK_NEUTRAL].eye, looks[EB_LOOK_NEUTRAL].eye },
				      .color = WHITE };
	f->last = now - 33;
	f->blinked = now - BLINK_MS;
	f->next_blink = now + (uint32_t)eb_face_random(f, 1500, 4000);
}

void eb_face_show(struct eb_face *f, enum eb_look look, uint32_t now)
{
	if (look != f->look) {
		f->before = eyes_at(f, now);
		f->look = look;
		f->since = now;
	}
}

void eb_face_look(struct eb_face *f, float x, float y)
{
	f->look_at[0] = CLAMP(x, -1.0f, 1.0f);
	f->look_at[1] = CLAMP(y, -1.0f, 1.0f);
}

/* How open the eyes are: they blink, and close a little while they change. */
static float opening(struct eb_face *f, uint32_t now)
{
	uint32_t since;
	float open = 1.0f;

	if ((int32_t)(now - f->next_blink) >= 0) {
		if (looks[f->look].blinks) {
			f->blinked = now;
		}
		/* Once in a while, two in a row. */
		f->next_blink = now + (eb_face_random(f, 0, 1) < 0.15f ?
				       280 : (uint32_t)eb_face_random(f, 2400, 6000));
	}
	since = now - f->blinked;
	if (since < BLINK_MS) {
		open = 1.0f - sinf(PI * since / BLINK_MS);
	}
	since = now - f->since;
	if (since < CHANGE_MS) {
		open *= 1.0f - 0.55f * sinf(PI * since / CHANGE_MS);
	}
	return open;
}

/* What each expression does by itself, `turn` being 2 pi for each second. */
static void alive(enum eb_look look, float turn, float *dx, float *dy, float *stretch)
{
	*dx = 0.0f;
	*dy = 0.0f;
	*stretch = 1.0f;
	switch (look) {
	case EB_LOOK_EXCITED:
	case EB_LOOK_LOVE:
		*dy = -7.0f * fabsf(sinf(turn * 1.1f));
		*stretch = 1.0f + 0.05f * sinf(turn * 2.2f);
		break;
	case EB_LOOK_HAPPY:
		*dy = -2.5f * sinf(turn * 0.7f);
		break;
	case EB_LOOK_SCARED:
		*dx = 1.8f * sinf(turn * 9.0f);
		*dy = sinf(turn * 7.3f);
		*stretch = 1.0f + 0.05f * sinf(turn * 0.9f);
		break;
	case EB_LOOK_ANGRY:
		*dy = 2.0f * sinf(turn * 0.8f);
		*stretch = 1.0f + 0.10f * sinf(turn * 0.8f);
		break;
	case EB_LOOK_SAD:
	case EB_LOOK_SLEEPY:
	case EB_LOOK_ASLEEP:
	case EB_LOOK_TIRED:
		*dy = 3.0f * sinf(turn * 0.28f);
		break;
	case EB_LOOK_THINKING:
		*dx = 7.0f * sinf(turn * 0.25f);
		break;
	case EB_LOOK_DIZZY:
		*dx = 6.0f * sinf(turn * 0.6f);
		*dy = 4.0f * sinf(turn * 1.2f);
		break;
	default:
		*dy = 0.8f * sinf(turn * 0.25f);
		break;
	}
}

/* Another shape, in the box from (x0, y0) to (x1, y1). */
static struct eb_shape *add(struct eb_face *f, enum kind kind, float x0, float y0, float x1,
			    float y1, const float color[3], float opacity)
{
	struct eb_shape *s = &f->shapes[f->count];

	__ASSERT_NO_MSG(f->count < EB_FACE_SHAPES);
	s->kind = kind;
	s->x0 = MAX((int)floorf(x0), 0);
	s->y0 = MAX((int)floorf(y0), 0);
	s->x1 = MIN((int)ceilf(x1), EB_LCD_W);
	s->y1 = MIN((int)ceilf(y1), EB_LCD_H);
	s->opacity = (uint16_t)(CLAMP(opacity, 0.0f, 1.0f) * 256.0f + 0.5f);
	for (int i = 0; i < 3; i++) {
		s->color[i] = (uint8_t)(color[i] + 0.5f);
	}
	if (s->x0 < s->x1 && s->y0 < s->y1 && s->opacity > 0) {
		f->count++;
		f->top = MIN(f->top, s->y0);
		f->bottom = MAX(f->bottom, s->y1);
	}
	return s;
}

static void add_eye(struct eb_face *f, const struct eb_eye *e, float x, float y, float near,
		    float open, float stretch, float heart_too, const float color[3])
{
	/* A closed eye is a thin bar, as in the original expressions. */
	float w = MAX(e->w * near + 3.0f * (1.0f - open), 1.0f);
	float h = MAX(e->h * stretch * near * open, 3.2f);
	float reach = MAX(w, h) + 4.0f;
	float rounder = ease(open * 1.6f);
	float cuts[2][3] = {
		{ e->top > 0.0f ? e->top * open : e->top, e->top_tilt, 0.0f },
		{ e->low > 0.0f ? e->low * open : e->low, e->low_tilt, e->bow * open },
	};
	struct eb_shape *s = add(f, SHAPE_EYE, x - reach, y - reach, x + reach, y + reach, color, 1.0f);

	s->x = x;
	s->y = y;
	s->eye.w = w;
	s->eye.h = h;
	s->eye.oval = e->oval * rounder;
	s->eye.heart = heart_too * rounder;
	s->eye.cos = cosf(e->tilt * PI / 180.0f);
	s->eye.sin = sinf(e->tilt * PI / 180.0f);
	s->eye.rounding = MIN(7.0f, 0.35f * MIN(w, h));
	for (int i = 0; i < 2; i++) {
		float height = h - cuts[i][0];          /* of the cut, over the eye's middle */
		float tilt = cuts[i][1] * PI / 180.0f;

		s->eye.cut[i].on = cuts[i][0] > -10.0f;
		s->eye.cut[i].edge = i == 0 ? -height : height;
		s->eye.cut[i].tan = tanf(tilt);
		s->eye.cut[i].cos = cosf(tilt);
		s->eye.cut[i].bow = cuts[i][2];
	}
}

/* A tear runs down from the right eye every three seconds. */
static void add_tear(struct eb_face *f, float t)
{
	static const float blue[3] = { 120.0f, 190.0f, 255.0f };
	float u = fmodf(t, 3.2f) / 1.5f;
	float x = EB_LCD_W / 2 + HOME_X + 22.0f, y = HOME_Y + 34.0f + 62.0f * u * u;
	float r = 7.0f * MIN(1.0f, 4.0f * u);

	if (t >= 0.8f && u < 1.0f) {
		struct eb_shape *s = add(f, SHAPE_TEAR, x - r - 3.0f, y - 3.0f * r - 3.0f, x + r + 3.0f,
					 y + r + 3.0f, blue, 5.0f * (1.0f - u));
		s->x = x;
		s->y = y;
		s->radius = r;
	}
}

/* Three dots, one after another. */
static void add_dots(struct eb_face *f, float t, const float color[3])
{
	for (int i = 0; i < 3; i++) {
		float up = MAX(0.0f, sinf(2.0f * PI * (t * 0.9f - i * 0.16f)));
		float x = EB_LCD_W / 2 + (i - 1) * 26.0f, y = 184.0f - 9.0f * up;
		struct eb_shape *s = add(f, SHAPE_DOT, x - 10.0f, y - 10.0f, x + 10.0f, y + 10.0f, color,
					 MIN(1.0f, t / 0.4f) * (0.45f + 0.55f * up));
		s->x = x;
		s->y = y;
		s->radius = 6.0f + 1.5f * up;
	}
}

/* Three letters z float up to the right. */
static void add_zzz(struct eb_face *f, float t, const float color[3])
{
	for (int i = 0; i < 3; i++) {
		float u = t * 0.33f - i / 3.0f;

		if (u < 0.0f) {
			continue;
		}
		u -= floorf(u);

		float size = 4.0f + 6.0f * u, box = size + 5.0f;
		float x = EB_LCD_W / 2 + 24.0f + 62.0f * u + 4.0f * sinf(6.0f * u), y = 90.0f - 66.0f * u;
		struct eb_shape *s = add(f, SHAPE_LETTER, x - box, y - box, x + box, y + box, color,
					 MIN(1.0f, 6.0f * u) * MIN(1.0f, 3.0f * (1.0f - u)));
		s->x = x;
		s->y = y;
		s->letter.size = size;
		s->letter.bar = 1.4f + u;
	}
}

/* A black spiral turns in an eye. */
static void add_spiral(struct eb_face *f, float t, float x, float y, int side)
{
	static const float black[3];
	struct eb_shape *s = add(f, SHAPE_SPIRAL, x - SPIRAL_R, y - SPIRAL_R, x + SPIRAL_R,
				 y + SPIRAL_R, black, t / 0.35f);

	s->x = x;
	s->y = y;
	s->spiral.phase = 1.1f * t;
	s->spiral.side = side;
}

void eb_face_update(struct eb_face *f, uint32_t now)
{
	const struct look *l = &looks[f->look];
	struct eb_eyes eyes = eyes_at(f, now);
	float t = (now - f->since) / 1000.0f;
	float k = 1.0f - expf(-(float)MIN(now - f->last, 200) / 1000.0f / GAZE_S);
	float open = CLAMP(opening(f, now), 0.0f, 1.0f);
	float dx, dy, stretch, x[2], y[2];

	f->last = now;
	for (int i = 0; i < 2; i++) {
		f->gaze[i] += k * (f->look_at[i] * l->gaze - f->gaze[i]);
	}
	alive(f->look, 2.0f * PI * t, &dx, &dy, &stretch);
	f->count = 0;
	f->top = EB_LCD_H;
	f->bottom = 0;
	for (int i = 0; i < 2; i++) {
		int side = i == 0 ? -1 : 1;

		x[i] = EB_LCD_W / 2 + side * HOME_X + eyes.eye[i].x + f->gaze[0] * GAZE_X + dx;
		y[i] = HOME_Y + eyes.eye[i].y + f->gaze[1] * GAZE_Y + dy;
		/* The eye on the side it looks at is a little bigger, as if it were a ball's. */
		add_eye(f, &eyes.eye[i], x[i], y[i], 1.0f + 0.07f * f->gaze[0] * side, open, stretch,
			eyes.heart, eyes.color);
	}
	switch (l->extra) {
	case EXTRA_TEAR:
		add_tear(f, t);
		break;
	case EXTRA_DOTS:
		add_dots(f, t, eyes.color);
		break;
	case EXTRA_ZZZ:
		add_zzz(f, t, eyes.color);
		break;
	case EXTRA_SPIRAL:
		add_spiral(f, t, x[0], y[0], -1);
		add_spiral(f, t, x[1], y[1], 1);
		break;
	default:
		break;
	}
}
