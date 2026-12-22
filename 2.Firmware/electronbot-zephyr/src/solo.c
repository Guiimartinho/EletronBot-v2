#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/atomic.h>

#include "card.h"
#include "clip.h"
#include "display.h"
#include "life.h"
#include "protocol.h"
#include "sensors.h"
#include "solo.h"

LOG_MODULE_REGISTER(eb_solo, CONFIG_EB_LOG_LEVEL);

#define PICTURE_MS  33
#define ASKED_MS    10000
#define CARD_MS     2           /* before asking the card's thread again */
#define PATIENCE_MS 2000        /* and for how long to do that */

#define ROW_BYTES   (EB_LCD_W * EB_BYTES_PER_PIXEL)
#define HALF_ROWS   (EB_STRIPE_ROWS / 2)
#define HALF_PIXELS (HALF_ROWS * EB_LCD_W)
#define HALF_BYTES  (HALF_ROWS * ROW_BYTES)

BUILD_ASSERT(2 * HALF_BYTES <= EB_RX_XFER_BYTES);

/* What the shell asked for. */
#define ASKED_LOOK  BIT(24)             /* and the expression */
#define ASKED_FILL  BIT(25)             /* and the colour */
#define ASKED_CLIP  BIT(26)             /* and what it is for */

static struct {
	struct eb_life life;
	uint8_t *buf;
	int half;                       /* the one to draw in */
	bool first;                     /* nothing of this picture went out yet */
	uint32_t due;                   /* when the next picture of the face is */
	int row, end;                   /* the rows of this one that are left */
	int top, bottom;                /* where there was something in the last one */
	uint32_t drawing;               /* cycles it is taking to draw */
	atomic_val_t asked;
	uint32_t asked_at;
} solo;

/* A clip from the card. */
static struct {
	bool on;
	struct eb_clip file;
	uint8_t shown;                  /* how many times, whole */
	bool painting;                  /* a picture is on its way to the display */
	size_t made;                    /* its pixels in this half of the buffer */
	uint32_t next;                  /* when the next picture is */
	uint32_t heard;                 /* when something last came from the card */
} clip;

static atomic_t request;
static struct eb_solo_view view = { .face = &solo.life.face };

void eb_solo_show(enum eb_look look)
{
	atomic_set(&request, ASKED_LOOK | look);
}

void eb_solo_fill(uint32_t rgb)
{
	atomic_set(&request, ASKED_FILL | (rgb & 0xffffff));
}

void eb_solo_play(enum eb_event event)
{
	atomic_set(&request, ASKED_CLIP | event);
}

void eb_solo_get(struct eb_solo_view *out)
{
	*out = view;
}

static bool past(uint32_t now, uint32_t when)
{
	return (int32_t)(now - when) >= 0;
}

/* Send the pixels in this half to the display, and go on in the other. */
static void send(size_t pixels)
{
	uint8_t *half = solo.buf + solo.half * HALF_BYTES;

	(void)eb_display_wait(K_MSEC(CONFIG_EB_LCD_TIMEOUT_MS));     /* for the other half */
	(void)eb_display_write(half, pixels * EB_BYTES_PER_PIXEL, !solo.first);
	solo.first = false;
	solo.half ^= 1;
}

/* A picture begins, in this part of the display. */
static void aim(int x, int y, int w, int h)
{
	(void)eb_display_wait(K_MSEC(CONFIG_EB_LCD_TIMEOUT_MS));
	(void)eb_display_set_window(x, x + w - 1, y, y + h - 1);
	solo.first = true;
}

/* ------------------------------------------------------------------- the face */

/* The whole display is the face's again. */
static void uncover_face(uint32_t now)
{
	solo.due = now;
	solo.row = solo.end = 0;
	solo.top = 0;
	solo.bottom = EB_LCD_H;
}

/* Which rows the next picture of the face takes, if there is one. */
static void begin_face(uint32_t now)
{
	struct eb_face *face = &solo.life.face;
	int top, bottom;

	if ((solo.asked & ASKED_LOOK) != 0) {
		eb_face_show(face, (enum eb_look)(solo.asked & 0xff), now);
		eb_face_update(face, now);
	}
	if (view.dark) {
		return;
	}
	top = face->top;
	bottom = face->bottom;
	if ((solo.asked & ASKED_FILL) != 0) {
		top = 0;
		bottom = EB_LCD_H;
	}
	solo.row = MIN(top, solo.top);
	solo.end = MAX(bottom, solo.bottom);
	solo.top = top;
	solo.bottom = bottom;
	solo.drawing = 0;
	aim(0, solo.row, EB_LCD_W, solo.end - solo.row);
}

static void draw_face(void)
{
	uint8_t *half = solo.buf + solo.half * HALF_BYTES;
	int rows = MIN(HALF_ROWS, solo.end - solo.row);
	uint32_t start = k_cycle_get_32();

	if ((solo.asked & ASKED_FILL) != 0) {
		for (int i = 0; i < rows * EB_LCD_W; i++) {
			half[3 * i] = solo.asked >> 16;
			half[3 * i + 1] = solo.asked >> 8;
			half[3 * i + 2] = solo.asked;
		}
	} else {
		eb_face_draw(&solo.life.face, solo.row, rows, half);
	}
	solo.drawing += k_cycle_get_32() - start;
	send(rows * EB_LCD_W);
	solo.row += rows;
	if (solo.row >= solo.end) {
		view.pictures++;
		view.draw_us = k_cyc_to_us_near32(solo.drawing);
	}
}

/* --------------------------------------------------------- a clip from the card */

static bool begin_clip(enum eb_event event, uint32_t now)
{
	if (!eb_card_open(event, (uint32_t)eb_face_random(&solo.life.face, 0, 65536))) {
		return false;
	}
	eb_clip_begin(&clip.file);
	clip.on = true;
	clip.shown = 0;
	clip.painting = false;
	clip.made = 0;
	clip.next = clip.heard = now;
	return true;
}

static void end_clip(uint32_t now)
{
	if (clip.on) {
		clip.on = false;
		eb_card_close();
		uncover_face(now);
	}
}

/* Go on with the clip. Returns how many ms to wait. */
static uint32_t play_clip(uint32_t now)
{
	const uint8_t *data;
	size_t len, left;

	if (!clip.painting && !past(now, clip.next)) {
		return clip.next - now;
	}
	if (clip.file.state == EB_CLIP_OVER) {
		end_clip(now);                  /* its last picture stayed long enough */
		return 0;
	}
	data = eb_card_data(&len);
	if (data == NULL && now - clip.heard < PATIENCE_MS) {
		return CARD_MS;
	}
	if (len == 0) {
		LOG_WRN("a clip that ends too soon, or a card that is too slow");
		end_clip(now);
		return 0;
	}
	clip.heard = now;
	left = len;
	switch (eb_clip_take(&clip.file, &data, &left, solo.buf + solo.half * HALF_BYTES, HALF_PIXELS,
			     &clip.made)) {
	case EB_CLIP_PICTURE:
		if (clip.file.w > 0) {
			clip.painting = true;
			aim(clip.file.x, clip.file.y, clip.file.w, clip.file.h);
		}
		/* One that comes late does not hurry the next ones. */
		clip.next = (now - clip.next < 100 ? clip.next : now) + clip.file.ms;
		break;
	case EB_CLIP_DONE:
		clip.painting = false;
		__fallthrough;
	case EB_CLIP_FULL:
		send(clip.made);
		clip.made = 0;
		break;
	case EB_CLIP_BAD:
		LOG_WRN("not a clip");
		end_clip(now);
		return 0;
	default:
		break;
	}
	if (clip.file.state == EB_CLIP_OVER && ++clip.shown < clip.file.times) {
		/* Once more. Ask now, so that it is here in time. */
		eb_clip_begin(&clip.file);
		eb_card_again();
	} else {
		eb_card_used(len - left);
	}
	return 0;
}

/* --------------------------------------------------------------- one or the other */

static struct eb_life_senses feel(void)
{
	struct eb_sensors_view v;

	eb_sensors_get(&v);
	return (struct eb_life_senses){
		.any = v.gestures || v.motion,
		.held = v.motion && v.senses.held,
		.accel = { v.accel[0], v.accel[1], v.accel[2] },
		.event = v.senses.event,
		.count = v.senses.count,
	};
}

/* A clip instead of the face, if it is time for one and there is one. */
static void choose(struct eb_life *life, uint32_t now)
{
	if (life->news != EB_EVENT_NONE) {
		/* A clip that was on makes way for its answer, which may be another one. */
		end_clip(now);
		(void)begin_clip(life->news, now);
	} else if (life->fancy && !clip.on && eb_face_random(&life->face, 0, 3) < 2) {
		(void)begin_clip(EB_EVENT_NONE, now);
	}
}

/* What it does now, thirty times a second. */
static void live(uint32_t now)
{
	struct eb_life *life = &solo.life;
	const struct eb_life_senses senses = feel();
	atomic_val_t asked = atomic_clear(&request);
	bool dark;

	eb_life_update(life, now, &senses);
	if (asked != 0) {
		end_clip(now);
		if ((asked & ASKED_CLIP) != 0) {
			(void)begin_clip((enum eb_event)(asked & 0xff), now);
			asked = 0;
		}
		solo.asked = asked;
		solo.asked_at = now;
	} else if (solo.asked != 0 && now - solo.asked_at >= ASKED_MS) {
		solo.asked = 0;
	}
	if (solo.asked == 0) {
		choose(life, now);
	}
	dark = life->dark && solo.asked == 0 && !clip.on;
	if (view.dark != dark) {
		view.dark = dark;
		eb_display_backlight(!dark);
	}
}

void eb_solo_start(uint8_t *buf)
{
	const struct eb_life_senses senses = feel();
	uint32_t now = k_uptime_get_32();

	LOG_INF("no program on the PC: the robot's own face");
	solo.buf = buf;
	solo.asked = 0;
	clip.on = false;
	uncover_face(now);
	eb_life_start(&solo.life, now, k_cycle_get_32(), &senses);
}

void eb_solo_stop(void)
{
	end_clip(k_uptime_get_32());
	(void)eb_display_wait(K_MSEC(CONFIG_EB_LCD_TIMEOUT_MS));
	(void)eb_display_set_window(0, EB_LCD_W - 1, 0, EB_LCD_H - 1);
	eb_display_backlight(true);
	view.dark = false;
}

uint32_t eb_solo_step(void)
{
	uint32_t now = k_uptime_get_32();

	if (solo.row < solo.end) {
		draw_face();
		return 0;
	}
	if (!(clip.on && clip.painting) && past(now, solo.due)) {
		/* A picture that comes late does not hurry the next ones. */
		solo.due = MAX(solo.due + PICTURE_MS, now + 1);
		live(now);
		if (!clip.on) {
			begin_face(now);
			return solo.row < solo.end ? 0 : PICTURE_MS;
		}
	}
	return clip.on ? MIN(play_clip(now), PICTURE_MS) : solo.due - now;
}
