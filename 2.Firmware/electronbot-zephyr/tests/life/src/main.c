/*
 * What the robot shows and does with no program on the PC.
 *
 * face: every expression, at several moments, against what the Studio draws at the same
 * moments (studio_reference.py runs its code when this test is built).
 * life: which expression, and when. Time is a number here, so hours pass at once.
 */
#include <math.h>
#include <stdlib.h>
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/ztest.h>

#include <nsi_host_trampolines.h>

#include "face.h"
#include "life.h"
#include "protocol.h"
#include "studio_reference.h"

static uint8_t mine[EB_FRAME_BYTES], studio[EB_FRAME_BYTES];

static int open_file(const char *path, int flags)
{
	int fd = nsi_host_open(path, flags);

	zassert_true(fd >= 0, "cannot open %s", path);
	return fd;
}

/* The whole picture, in bands as the firmware draws it. */
static void draw(const struct eb_face *f, uint8_t *rgb)
{
	for (int row = 0; row < EB_LCD_H; row += 30) {
		eb_face_draw(f, row, 30, rgb + row * EB_LCD_W * 3);
	}
}

ZTEST(face, test_the_names_are_the_studios)
{
	zassert_equal(ARRAY_SIZE(studio_looks), EB_LOOKS);
	for (int i = 0; i < EB_LOOKS; i++) {
		zassert_str_equal(eb_look_name(i), studio_looks[i]);
	}
}

ZTEST(face, test_the_pictures_are_the_studios)
{
	int fd = open_file(STUDIO_FACES, 0);
	int worst = 0;

	for (int look = 0; look < EB_LOOKS; look++) {
		struct eb_face f;

		eb_face_init(&f, 0, 1);
		f.next_blink = 1000000;
		eb_face_show(&f, look, 0);
		for (size_t i = 0; i < ARRAY_SIZE(studio_steps); i++) {
			int far = 0, most = 0;

			eb_face_look(&f, studio_steps[i].x, studio_steps[i].y);
			if (studio_steps[i].blink) {
				f.blinked = studio_steps[i].ms;
			}
			eb_face_update(&f, studio_steps[i].ms);
			if (!studio_steps[i].compare) {
				continue;
			}
			draw(&f, mine);
			zassert_equal(nsi_host_read(fd, studio, sizeof(studio)), sizeof(studio));
			for (size_t n = 0; n < sizeof(mine); n++) {
				int by = abs(mine[n] - studio[n]);

				most = MAX(most, by);
				far += by > 2;
			}
			worst = MAX(worst, most);
			/* The display shows 6 bits of each byte. */
			zassert_true(most <= 4 && far < 60, "%s at %u ms: %d bytes differ, by up to %d",
				     eb_look_name(look), studio_steps[i].ms, far, most);
			/* Nothing outside the rows it says it takes. */
			for (int y = 0; y < EB_LCD_H; y++) {
				bool empty = true;

				for (int n = 0; n < EB_LCD_W * 3; n++) {
					empty = empty && studio[y * EB_LCD_W * 3 + n] == 0;
				}
				zassert_true(empty || (y >= f.top && y < f.bottom), "%s, row %d",
					     eb_look_name(look), y);
			}
		}
	}
	nsi_host_close(fd);
	TC_PRINT("the farthest byte is %d away\n", worst);
}

/* For the report: all of them, some moments after they came. */
ZTEST(face, test_save_the_pictures)
{
	static const char head[] = "P6\n1440 720\n255\n";
	static uint8_t row[6][EB_LCD_W * 3];
	static struct eb_face f[EB_LOOKS];
	int fd = open_file(FACES_PPM, 01 | 01000);

	for (int look = 0; look < EB_LOOKS; look++) {
		eb_face_init(&f[look], 0, 1);
		f[look].next_blink = 1000000;
		eb_face_show(&f[look], look, 0);
		eb_face_update(&f[look], 1650);
		zassert_true(f[look].count >= 2);
	}
	nsi_host_write(fd, head, sizeof(head) - 1);
	for (int y = 0; y < 3 * EB_LCD_H; y++) {
		for (int i = 0; i < 6; i++) {
			eb_face_draw(&f[y / EB_LCD_H * 6 + i], y % EB_LCD_H, 1, row[i]);
		}
		nsi_host_write(fd, row, sizeof(row));
	}
	nsi_host_close(fd);
}

ZTEST_SUITE(face, NULL, NULL, NULL, NULL, NULL);

/* ----------------------------------------------------------------------- life */

static struct eb_life life;
static struct eb_life_senses senses;
static uint32_t now;

static void start(uint32_t at)
{
	senses = (struct eb_life_senses){ .any = true, .accel = { 0, 0, 1 }, .count = 5,
					  .event = EB_EVENT_WAVE };
	now = at;
	eb_life_start(&life, now, 12345, &senses);
}

/* Let `ms` pass, a picture every 33 ms, calling `each` after every one. */
static void pass(uint32_t ms, void (*each)(void))
{
	for (uint32_t end = now + ms; (int32_t)(now - end) < 0; now += 33) {
		eb_life_update(&life, now, &senses);
		if (each != NULL) {
			each();
		}
	}
}

static void happen(enum eb_event event)
{
	senses.event = event;
	senses.count = (senses.count + 1) % 16;
}

/* How open the display's left eye is: half its height. */
static float height(void)
{
	return life.face.shapes[0].eye.h;
}

static void assert_look(enum eb_look look)
{
	zassert_equal(life.face.look, look, "%s, not %s", eb_look_name(life.face.look),
		      eb_look_name(look));
}

ZTEST(life, test_it_opens_its_eyes)
{
	start(1000);
	eb_life_update(&life, now, &senses);
	zassert_true(height() < 6, "closed at first (%d)", (int)height());
	pass(400, NULL);
	assert_look(EB_LOOK_NEUTRAL);
	zassert_within(height(), 38, 1);
}

static int blinks, glances;
static bool shut;
static float last_x;

static void watch_the_eyes(void)
{
	bool closed = height() < 12;

	blinks += closed && !shut;
	shut = closed;
	glances += life.face.look_at[0] != last_x;
	last_x = life.face.look_at[0];
	zassert_true(fabsf(life.face.look_at[0]) <= 0.8f && fabsf(life.face.look_at[1]) <= 0.4f);
}

ZTEST(life, test_it_blinks_and_looks_around)
{
	blinks = glances = 0;
	start(0);
	pass(500, NULL);
	pass(60000, watch_the_eyes);
	zassert_between_inclusive(blinks, 8, 30, "%d blinks in a minute", blinks);
	zassert_between_inclusive(glances, 8, 45, "%d glances in a minute", glances);
}

static uint32_t looks_seen, neutral;

static void watch_the_looks(void)
{
	looks_seen |= BIT(life.face.look);
	neutral += life.face.look == EB_LOOK_NEUTRAL;
}

ZTEST(life, test_it_has_whims)
{
	looks_seen = neutral = 0;
	start(0);
	senses.any = false;             /* with no sensors it does not fall asleep */
	pass(3600000, watch_the_looks);
	zassert_true(POPCOUNT(looks_seen) >= 7, "%x", looks_seen);
	zassert_false(looks_seen & (BIT(EB_LOOK_ASLEEP) | BIT(EB_LOOK_SLEEPY) | BIT(EB_LOOK_DIZZY)));
	zassert_true(neutral > 3600000 / 33 * 8 / 10, "neutral most of the time");
}

/* The answers are the Studio's: the expression, for how long, and where the eyes go. */
ZTEST(life, test_it_answers_as_in_the_studio)
{
	/* In the order of their numbers, as the Studio has them (link.py). */
	zassert_equal(ARRAY_SIZE(studio_reflexes), EB_EVENTS - 1);
	for (int e = 1; e < EB_EVENTS; e++) {
		uint32_t ms = studio_reflexes[e - 1].ms;
		int places = studio_reflexes[e - 1].places;
		uint32_t t0;

		start(0);
		pass(2000, NULL);
		happen(e);
		t0 = now;
		eb_life_update(&life, now, &senses);
		for (int i = 0; i < 26; i++) {
			int place = (int)(i * places / 26);

			now = t0 + ms * i / 26 + 1;
			eb_life_update(&life, now, &senses);
			zassert_str_equal(eb_look_name(life.face.look), studio_reflexes[e - 1].look,
					  "%s", studio_reflexes[e - 1].event);
			if (places > 0) {
				zassert_within(life.face.look_at[0], studio_reflexes[e - 1].place[place][0],
					       0.001f, "%s, place %d", studio_reflexes[e - 1].event, place);
				zassert_within(life.face.look_at[1], studio_reflexes[e - 1].place[place][1],
					       0.001f, "%s, place %d", studio_reflexes[e - 1].event, place);
			}
		}
		now = t0 + ms + 1;
		eb_life_update(&life, now, &senses);
		assert_look(EB_LOOK_NEUTRAL);
	}
}

ZTEST(life, test_what_happened_before_is_not_news)
{
	start(0);
	pass(3000, NULL);
	assert_look(EB_LOOK_NEUTRAL);
	/* The same thing again is. */
	happen(EB_EVENT_WAVE);
	pass(100, NULL);
	assert_look(EB_LOOK_HAPPY);
}

ZTEST(life, test_the_last_thing_counts)
{
	start(0);
	pass(1000, NULL);
	happen(EB_EVENT_SHAKEN);
	pass(500, NULL);
	assert_look(EB_LOOK_DIZZY);
	happen(EB_EVENT_PUT_DOWN);
	pass(500, NULL);
	assert_look(EB_LOOK_HAPPY);
	pass(2000, NULL);
	assert_look(EB_LOOK_NEUTRAL);
}

ZTEST(life, test_in_somebodys_hands)
{
	start(0);
	pass(1000, NULL);
	happen(EB_EVENT_PICKED_UP);
	senses.held = true;
	pass(500, NULL);
	assert_look(EB_LOOK_SURPRISED);
	pass(2000, NULL);
	assert_look(EB_LOOK_CURIOUS);
	/* Its left side, the display's right, goes up: gravity pulls to the other. */
	senses.accel[1] = 0.5f;
	senses.accel[2] = 0.87f;
	pass(500, NULL);
	zassert_within(life.face.look_at[0], -0.8f, 0.01f);
	zassert_true(life.face.gaze[0] < -0.7f);
	/* Upside down the eyes go up. */
	senses.accel[1] = 0.0f;
	senses.accel[2] = -1.0f;
	pass(500, NULL);
	zassert_within(life.face.look_at[1], -1.0f, 0.01f);
	/* Nobody falls asleep like that. */
	pass(CONFIG_EB_LIFE_DROWSY_S * 2000, NULL);
	assert_look(EB_LOOK_CURIOUS);
}

ZTEST(life, test_it_falls_asleep_and_wakes_up)
{
	start(0);
	pass(CONFIG_EB_LIFE_DROWSY_S * 1000 - 5000, NULL);
	zassert_not_equal(life.face.look, EB_LOOK_SLEEPY);
	pass(6000, NULL);
	assert_look(EB_LOOK_SLEEPY);
	pass(60000, NULL);
	assert_look(EB_LOOK_ASLEEP);
	zassert_false(life.dark);
	pass(CONFIG_EB_LIFE_DARK_S * 1000, NULL);
	zassert_true(life.dark);

	happen(EB_EVENT_NEAR);
	pass(33, NULL);
	zassert_false(life.dark, "the display is on at once");
	assert_look(EB_LOOK_SURPRISED);
	pass(20000, NULL);
	zassert_not_equal(life.face.look, EB_LOOK_ASLEEP);
}

/* The clock goes back to 0 after 49 days. */
ZTEST(life, test_the_clock_starts_again)
{
	start(UINT32_MAX - 30000);
	blinks = glances = 0;
	pass(500, NULL);
	pass(60000, watch_the_eyes);
	zassert_true(now < 40000);
	zassert_between_inclusive(blinks, 8, 30);
	zassert_between_inclusive(glances, 8, 45);
	happen(EB_EVENT_LEFT);
	pass(100, NULL);
	assert_look(EB_LOOK_CURIOUS);
}

ZTEST_SUITE(life, NULL, NULL, NULL, NULL, NULL);
