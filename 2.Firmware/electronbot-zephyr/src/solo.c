#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/atomic.h>

#include "display.h"
#include "life.h"
#include "protocol.h"
#include "sensors.h"
#include "solo.h"

LOG_MODULE_REGISTER(eb_solo, CONFIG_EB_LOG_LEVEL);

#define PICTURE_MS  33
#define ASKED_MS    10000

#define ROW_BYTES   (EB_LCD_W * EB_BYTES_PER_PIXEL)
#define BAND_ROWS   (EB_STRIPE_ROWS / 2)
#define BAND_BYTES  (BAND_ROWS * ROW_BYTES)

BUILD_ASSERT(2 * BAND_BYTES <= EB_RX_XFER_BYTES);

/* What the shell asked for. */
#define ASKED_LOOK  BIT(24)             /* and the expression */
#define ASKED_FILL  BIT(25)             /* and the colour */

static struct {
	struct eb_life life;
	uint8_t *buf;
	int half;                       /* the one to draw in */
	uint32_t due;                   /* when the next picture is */
	int row, end;                   /* the rows of this one that are left */
	bool first;                     /* none of them went out yet */
	int top, bottom;                /* where there was something in the last one */
	uint32_t drawing;               /* cycles it is taking to draw */
	atomic_val_t asked;
	uint32_t asked_at;
} solo;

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

void eb_solo_get(struct eb_solo_view *out)
{
	*out = view;
}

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

void eb_solo_start(uint8_t *buf)
{
	const struct eb_life_senses senses = feel();
	uint32_t now = k_uptime_get_32();

	LOG_INF("no program on the PC: the robot's own face");
	solo.buf = buf;
	solo.due = now;
	solo.row = solo.end = 0;
	solo.top = 0;                   /* there may be anything on the display */
	solo.bottom = EB_LCD_H;
	solo.asked = 0;
	eb_life_start(&solo.life, now, k_cycle_get_32(), &senses);
}

void eb_solo_stop(void)
{
	(void)eb_display_wait(K_MSEC(CONFIG_EB_LCD_TIMEOUT_MS));
	(void)eb_display_set_window(0, EB_LCD_W - 1, 0, EB_LCD_H - 1);
	eb_display_backlight(true);
	view.dark = false;
}

/* What the next picture is, and which rows it takes. False: there is none to draw. */
static bool begin(uint32_t now)
{
	struct eb_face *face = &solo.life.face;
	const struct eb_life_senses senses = feel();
	atomic_val_t asked = atomic_clear(&request);
	int top, bottom;

	eb_life_update(&solo.life, now, &senses);
	if (asked != 0) {
		solo.asked = asked;
		solo.asked_at = now;
	}
	if (solo.asked != 0 && now - solo.asked_at >= ASKED_MS) {
		solo.asked = 0;
	}
	if ((solo.asked & ASKED_LOOK) != 0) {
		eb_face_show(face, (enum eb_look)(solo.asked & 0xff), now);
		eb_face_update(face, now);
	}

	if (view.dark != (solo.life.dark && solo.asked == 0)) {
		view.dark = !view.dark;
		eb_display_backlight(!view.dark);
	}
	if (view.dark) {
		return false;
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
	solo.first = true;
	solo.drawing = 0;
	(void)eb_display_wait(K_MSEC(CONFIG_EB_LCD_TIMEOUT_MS));
	(void)eb_display_set_window(0, EB_LCD_W - 1, solo.row, solo.end - 1);
	return true;
}

static void draw(int rows, uint8_t *band)
{
	uint32_t start = k_cycle_get_32();

	if ((solo.asked & ASKED_FILL) != 0) {
		for (int i = 0; i < rows * EB_LCD_W; i++) {
			band[3 * i] = solo.asked >> 16;
			band[3 * i + 1] = solo.asked >> 8;
			band[3 * i + 2] = solo.asked;
		}
	} else {
		eb_face_draw(&solo.life.face, solo.row, rows, band);
	}
	solo.drawing += k_cycle_get_32() - start;
}

uint32_t eb_solo_step(void)
{
	uint8_t *band = solo.buf + solo.half * BAND_BYTES;
	uint32_t now = k_uptime_get_32();
	int rows;

	if (solo.row >= solo.end) {
		if ((int32_t)(solo.due - now) > 0) {
			return solo.due - now;
		}
		/* A picture that comes late does not hurry the next ones. */
		solo.due = MAX(solo.due + PICTURE_MS, now + 1);
		if (!begin(now)) {
			return PICTURE_MS;
		}
	}
	rows = MIN(BAND_ROWS, solo.end - solo.row);
	draw(rows, band);
	(void)eb_display_wait(K_MSEC(CONFIG_EB_LCD_TIMEOUT_MS));     /* for the other half */
	(void)eb_display_write(band, rows * ROW_BYTES, !solo.first);
	solo.first = false;
	solo.half ^= 1;
	solo.row += rows;
	if (solo.row >= solo.end) {
		view.pictures++;
		view.draw_us = k_cyc_to_us_near32(solo.drawing);
	}
	return 0;
}
