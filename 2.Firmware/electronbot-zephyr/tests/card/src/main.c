/*
 * Clips from the microSD card: files that the PC's converter wrote (make_card.py), read from
 * a card with a FAT file system and shown on a display, both made up (fakes.h).
 */
#include <stdlib.h>
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/sys/byteorder.h>
#include <zephyr/ztest.h>

#include "card.h"
#include "clip.h"
#include "clips.h"
#include "fakes.h"
#include "protocol.h"
#include "solo.h"

#define PIXELS  (EB_LCD_W * EB_LCD_H)

static uint8_t file[256 * 1024], other[256 * 1024];
static uint8_t pictures[16][EB_FRAME_BYTES];

/* What none of this may ever do. */
static void nothing_odd(void)
{
	zassert_false(card.misaligned, "a buffer that the card's controller cannot write to");
	zassert_false(card.left_half, "a second start of the card after one that failed");
	zassert_true(card.writes == 0 || card.may_write, "the card was written to");
	zassert_false(screen.touched, "pixels that changed on their way to the display");
	zassert_false(screen.outside, "pixels outside the window");
}

static void *read_pictures(void)
{
	zassert_equal(generated("pictures.bin", pictures, sizeof(pictures)), sizeof(pictures));
	return NULL;
}

/* ------------------------------------------------------------------ the decoder */

/* Decode a file in pieces of `piece` bytes, `room` pixels at a time, and compare its
 * pictures with those at `expected`. */
static void decode(const uint8_t *data, size_t size, size_t piece, size_t room,
		   uint8_t (*expected)[EB_FRAME_BYTES], int count)
{
	static uint8_t now[EB_FRAME_BYTES], band[EB_FRAME_BYTES];
	struct eb_clip c;
	size_t at = 0, made = 0, painted = 0;
	int shown = 0;

	memset(now, 0, sizeof(now));
	eb_clip_begin(&c);
	for (;;) {
		const uint8_t *from = data + at;
		size_t left = MIN(piece, size - at), was = left;
		enum eb_clip_step step = eb_clip_take(&c, &from, &left, band, room, &made);

		at += was - left;
		zassert_equal_ptr(from, data + at);
		zassert_true(made <= room);
		if (step == EB_CLIP_FULL || step == EB_CLIP_DONE) {
			for (size_t i = 0; i < made; i++, painted++) {
				size_t x = c.x + painted % c.w, y = c.y + painted / c.w;

				memcpy(&now[(y * EB_LCD_W + x) * 3], &band[i * 3], 3);
			}
			made = 0;
		}
		if (step == EB_CLIP_PICTURE) {
			painted = 0;
			shown++;
		}
		if (step == EB_CLIP_DONE) {
			zassert_equal(painted, c.w * c.h);
			zassert_mem_equal(now, expected[shown - 1], sizeof(now), "picture %d", shown);
		}
		if (step == EB_CLIP_END) {
			break;
		}
		zassert_not_equal(step, EB_CLIP_BAD);
		zassert_true(step != EB_CLIP_MORE || at < size, "it wants more than there is");
	}
	zassert_equal(at, size, "%zu bytes left over", size - at);
	zassert_equal(shown, count);
}

ZTEST(clip, test_it_reads_what_the_converter_writes)
{
	static const struct {
		size_t piece, room;
	} ways[] = { { 4096, 7200 }, { 512, 7200 }, { 1, 5000 }, { 7, 241 }, { 100000, PIXELS } };
	int first = 0;

	for (size_t i = 0; i < ARRAY_SIZE(clips); i++) {
		size_t size = generated(clips[i].file, file, sizeof(file));

		zassert_true(size > 0);
		for (size_t w = 0; w < ARRAY_SIZE(ways); w++) {
			decode(file, size, ways[w].piece, ways[w].room, &pictures[first], clips[i].pictures);
		}
		first += clips[i].pictures;
	}
	zassert_equal(first, ARRAY_SIZE(pictures));
}

static enum eb_clip_step last_step(const uint8_t *data, size_t size)
{
	static uint8_t band[977 * 3 + 8];
	struct eb_clip c;
	size_t made = 0;
	enum eb_clip_step step;

	eb_clip_begin(&c);
	do {
		size_t was = size;

		memset(&band[977 * 3], 0xa5, 8);
		step = eb_clip_take(&c, &data, &size, band, 977, &made);
		zassert_true(size <= was && made <= 977);
		for (int i = 0; i < 8; i++) {
			zassert_equal(band[977 * 3 + i], 0xa5, "it wrote past the end");
		}
		zassert_true(step == EB_CLIP_BAD ||
			     (c.x + c.w <= EB_LCD_W && c.y + c.h <= EB_LCD_H));
		if (step == EB_CLIP_FULL || step == EB_CLIP_DONE) {
			made = 0;
		}
	} while (step != EB_CLIP_BAD && step != EB_CLIP_END && !(step == EB_CLIP_MORE && size == 0));
	return step;
}

ZTEST(clip, test_files_that_are_not_clips)
{
	static const struct {
		uint8_t at, value;
	} wrong[] = {
		{ 0, 'e' }, { 3, '2' },                 /* another kind of file */
		{ 4, 0 },                               /* no pictures (there are 1, 0 of them) */
		{ 14, 1 }, { 15, 1 },                   /* outside the display */
		{ 16, 0 }, { 17, 0 },                   /* a picture of some width and no height */
		{ 17, 239 },                            /* more pixels than it says */
	};
	size_t size = generated("Party time.ebc", file, sizeof(file));

	zassert_equal(last_step(file, size), EB_CLIP_END);
	for (size_t i = 0; i < ARRAY_SIZE(wrong); i++) {
		memcpy(other, file, size);
		other[wrong[i].at] = wrong[i].value;
		zassert_equal(last_step(other, size), EB_CLIP_BAD, "byte %d", wrong[i].at);
	}
	zassert_equal(last_step(file, size - 1), EB_CLIP_MORE);
	zassert_equal(last_step(file, 5), EB_CLIP_MORE);
	zassert_equal(last_step(file, 0), EB_CLIP_MORE);
}

/* Whatever is in the file, it neither writes outside the band nor goes on for ever. */
ZTEST(clip, test_damaged_files_do_no_harm)
{
	size_t size = generated("near.ebc", file, sizeof(file));
	uint32_t seed = 1;
	int bad = 0;

	for (int i = 0; i < 3000; i++) {
		size_t cut;

		memcpy(other, file, size);
		for (int n = 0; n <= i % 8; n++) {
			seed = seed * 1664525U + 1013904223U;
			other[(seed >> 8) % (n % 2 == 0 ? size : 40)] = seed >> 24;
		}
		cut = i % 3 == 0 ? (seed >> 4) % size : size;
		bad += last_step(other, cut) == EB_CLIP_BAD;
	}
	zassert_true(bad > 300, "only %d of them", bad);
}

ZTEST_SUITE(clip, NULL, read_pictures, NULL, NULL, NULL);

/* --------------------------------------------------------------------- the card */

static bool mounted(void)
{
	struct eb_card_view v;

	eb_card_get(&v);
	return v.mounted;
}

static bool started(void)
{
	return !card.new && mounted();
}

static bool within(int ms, bool (*what)(void), bool wanted)
{
	for (; ms > 0 && what() != wanted; ms -= 10) {
		k_msleep(10);
	}
	return what() == wanted;
}

/* A card that works, and the firmware knows it. */
static void good_card(void *fixture)
{
	static bool running;

	ARG_UNUSED(fixture);
	if (!running) {
		running = true;
		eb_card_start();
	}
	card_insert();
	eb_card_close();
	zassert_true(within(5000, started, true), "it does not see the card");
	card.may_write = false;
	card.writes = 0;
}

/* Read a clip to its end. */
static size_t read_all(uint8_t *to, size_t size, size_t bite)
{
	size_t got = 0;

	for (int tries = 0; tries < 2000;) {
		size_t len;
		const uint8_t *data = eb_card_data(&len);

		if (data == NULL) {
			tries++;
			k_msleep(1);
			continue;
		}
		if (len == 0) {
			return got;
		}
		len = MIN(len, bite);
		zassert_true(got + len <= size);
		memcpy(to + got, data, len);
		eb_card_used(len);
		got += len;
	}
	zassert_true(false, "the card's thread does not answer");
	return 0;
}

static void check_clip(enum eb_event event, uint32_t any, const char *name)
{
	size_t size = generated(name, file, sizeof(file)), got;

	zassert_true(eb_card_open(event, any), "no clip for %s", eb_senses_name(event));
	got = read_all(other, sizeof(other), 1000);
	zassert_equal(got, size, "%s: %zu bytes, not %zu", name, got, size);
	zassert_mem_equal(other, file, size, "%s", name);
}

ZTEST(card, test_what_the_clips_are_for)
{
	static const uint8_t wanted[EB_EVENTS] = {
		[EB_EVENT_NONE] = 1, [EB_EVENT_WAVE] = 1, [EB_EVENT_NEAR] = 2, [EB_EVENT_DOWN] = 1,
		[EB_EVENT_LEFT] = 1, [EB_EVENT_PICKED_UP] = 1, [EB_EVENT_SHAKEN] = 1,
	};
	struct eb_card_view v;

	eb_card_get(&v);
	zassert_mem_equal(v.clips, wanted, sizeof(wanted));
	zassert_between_inclusive(v.size_kb, 7000, 8192);
	zassert_between_inclusive(v.free_kb, 5000, v.size_kb - 500);
	zassert_false(eb_card_open(EB_EVENT_UP, 0));
	nothing_odd();
}

ZTEST(card, test_it_reads_them_whole)
{
	check_clip(EB_EVENT_WAVE, 0, "wave.ebc");
	check_clip(EB_EVENT_PICKED_UP, 7, "PICKED_UP.EBC");
	check_clip(EB_EVENT_NONE, 123456, "Party time.ebc");
	check_clip(EB_EVENT_LEFT, 0, "left.ebc");
	nothing_odd();
}

ZTEST(card, test_it_chooses_among_several)
{
	check_clip(EB_EVENT_NEAR, 0, "near.ebc");
	check_clip(EB_EVENT_NEAR, 1, "near-2.ebc");
	check_clip(EB_EVENT_NEAR, 2, "near.ebc");
	nothing_odd();
}

ZTEST(card, test_again_and_others_before_the_end)
{
	size_t len, size;

	for (int i = 0; i < 4; i++) {
		zassert_true(eb_card_open(EB_EVENT_WAVE, 0));
		/* Leave it at once, after its first bytes, or with everything read ahead. */
		k_msleep(i * 3);
		if (eb_card_data(&len) != NULL) {
			eb_card_used(MIN(len, 10));
		}
		if (i == 3) {
			eb_card_close();
			k_msleep(5);
		}
		check_clip(EB_EVENT_NEAR, i, i % 2 == 0 ? "near.ebc" : "near-2.ebc");
	}
	size = generated("wave.ebc", file, sizeof(file));
	zassert_true(eb_card_open(EB_EVENT_WAVE, 0));
	k_msleep(5);
	for (int i = 0; i < 3; i++) {
		/* In the middle of it, and at its end. */
		eb_card_again();
		zassert_equal(read_all(other, sizeof(other), 4096), size);
		zassert_mem_equal(other, file, size);
		if (i == 1) {
			eb_card_again();
			k_msleep(5);
			(void)eb_card_data(&len);
			eb_card_used(len);
		}
	}
	nothing_odd();
}

ZTEST(card, test_a_card_that_is_pulled_out)
{
	uint32_t reads;

	zassert_true(eb_card_open(EB_EVENT_WAVE, 0));
	card.breaks_after = 10;
	zassert_true(read_all(other, sizeof(other), 4096) < 236327);
	zassert_false(mounted());
	zassert_false(eb_card_open(EB_EVENT_WAVE, 0));

	/* It looks for one now and then, */
	card.starts = 0;
	reads = card.reads;
	k_msleep(10000);
	zassert_between_inclusive(card.starts, 4, 6);
	zassert_equal(card.reads, reads);
	zassert_false(mounted());

	/* and finds the next one. */
	card_insert();
	zassert_true(within(3000, mounted, true));
	check_clip(EB_EVENT_WAVE, 0, "wave.ebc");
	nothing_odd();
}

ZTEST(card, test_cards_without_clips)
{
	struct eb_card_view v;

	/* A card with other things: the folder's two entries, as deleted. */
	card_insert();
	for (size_t i = 0; i < CARD_BYTES; i += 32) {
		if (memcmp(&card_image[i], "FILE~1  ", 8) == 0 && card_image[i + 11] == 0x10) {
			card_image[i] = card_image[i - 32] = 0xe5;
			break;
		}
	}
	zassert_true(within(5000, started, true));
	eb_card_get(&v);
	for (int e = 0; e < EB_EVENTS; e++) {
		zassert_equal(v.clips[e], 0);
		zassert_false(eb_card_open(e, 0));
	}

	/* None. */
	card.there = false;
	zassert_true(within(3000, mounted, false));

	/* A card with no file system stays as it is. */
	card_insert();
	memset(card_image, 0, sizeof(card_image));
	k_msleep(10000);
	zassert_false(card.new);
	zassert_false(mounted());
	nothing_odd();
}

ZTEST_SUITE(card, NULL, NULL, good_card, NULL, NULL);

/* ---------------------------------------------------------- the card, from the PC */

#define PIECE EB_MESSAGE_DATA

/* As the receive buffers are. */
static uint8_t piece[PIECE] __aligned(16);

/* The files on it, without what a program on the PC does not see. */
static const struct {
	const char *name;
	enum eb_event event;
} files[] = {
	{ "wave.ebc", EB_EVENT_WAVE }, { "near.ebc", EB_EVENT_NEAR }, { "near-2.ebc", EB_EVENT_NEAR },
	{ "Party time.ebc", EB_EVENT_NONE }, { "PICKED_UP.EBC", EB_EVENT_PICKED_UP },
	{ "shaken.ebc", EB_EVENT_SHAKEN }, { "down.ebc", EB_EVENT_DOWN }, { "left.ebc", EB_EVENT_LEFT },
};

/* The size of a clip, or -1, and how many there are. */
static int size_on_card(const char *name, int *all)
{
	static uint8_t out[1024];
	uint32_t there;
	size_t used;
	int here = eb_card_list(0, out, sizeof(out), &used, &there), size = -1;
	const uint8_t *entry = out;

	zassert_equal(here, there, "%d of %d", here, there);
	for (int i = 0; i < here; i++) {
		size_t len = entry[EB_ENTRY_LENGTH_OFF];

		if (len == strlen(name) && memcmp(&entry[EB_ENTRY_NAME_OFF], name, len) == 0) {
			size = sys_get_le32(entry);
		}
		entry += EB_ENTRY_NAME_OFF + len;
	}
	zassert_equal_ptr(entry, out + used);
	if (all != NULL) {
		*all = here;
	}
	return size;
}

/* Send `size` bytes of `file` as the clip `name`, but not the last `less`. */
static int send(const char *name, size_t size, size_t less)
{
	int ret = 0;

	for (size_t at = 0; at < size - less && ret == 0; at += PIECE) {
		size_t len = MIN(PIECE, size - less - at);

		memcpy(piece, file + at, len);
		ret = eb_card_write(name, at, size, piece, len);
	}
	return ret;
}

static void good_card_to_write(void *fixture)
{
	good_card(fixture);
	card.may_write = true;
}

ZTEST(pc, test_the_list)
{
	uint8_t out[128];
	uint32_t all;
	size_t used;
	int first = 0;

	/* As many as there is room for, each time. */
	for (int times = 0; first < ARRAY_SIZE(files); times++) {
		const uint8_t *entry = out;
		int here = eb_card_list(first, out, 50, &used, &all);

		zassert_true(here > 0 && times < 8);
		zassert_true(used <= 50);
		zassert_equal(all, ARRAY_SIZE(files));
		for (int i = 0; i < here; i++, first++) {
			size_t len = entry[EB_ENTRY_LENGTH_OFF];

			zassert_equal(len, strlen(files[first].name));
			zassert_mem_equal(&entry[EB_ENTRY_NAME_OFF], files[first].name, len);
			zassert_equal(entry[EB_ENTRY_EVENT_OFF], files[first].event);
			zassert_equal(sys_get_le32(entry),
				      generated(files[first].name, file, sizeof(file)));
			entry += EB_ENTRY_NAME_OFF + len;
		}
		zassert_equal_ptr(entry, out + used);
	}
	zassert_equal(eb_card_list(first, out, sizeof(out), &used, &all), 0);
	zassert_equal(used, 0);
	zassert_equal(all, ARRAY_SIZE(files));
	zassert_equal(card.writes, 0);
	nothing_odd();
}

ZTEST(pc, test_a_new_clip)
{
	size_t size = generated("wave.ebc", file, sizeof(file)), last = size % PIECE;
	struct eb_card_view before, after;

	eb_card_get(&before);
	zassert_ok(send("up.ebc", size, last));
	/* It is not there before it is whole, */
	zassert_equal(size_on_card("up.ebc", NULL), -1);
	zassert_false(eb_card_open(EB_EVENT_UP, 0));
	memcpy(piece, file + size - last, last);
	zassert_ok(eb_card_write("up.ebc", size - last, size, piece, last));
	/* and then it is one more, */
	zassert_equal(size_on_card("up.ebc", NULL), size);
	eb_card_get(&after);
	zassert_equal(after.clips[EB_EVENT_UP], 1);
	zassert_within(before.free_kb - after.free_kb, size / 1024, 1);
	check_clip(EB_EVENT_UP, 0, "wave.ebc");
	check_clip(EB_EVENT_WAVE, 0, "wave.ebc");

	/* also after the card was somewhere else. */
	card.there = false;
	zassert_true(within(5000, mounted, false));
	card_insert_again();
	zassert_true(within(5000, started, true));
	check_clip(EB_EVENT_UP, 0, "wave.ebc");
	check_clip(EB_EVENT_NEAR, 1, "near-2.ebc");
	nothing_odd();
}

ZTEST(pc, test_one_in_the_place_of_another)
{
	size_t size = generated("wave.ebc", file, sizeof(file));
	int all;

	/* One that does not arrive leaves the other as it was, however many there are; */
	zassert_equal(size_on_card("wave.ebc", &all), size);
	for (int i = 0; i < 5; i++) {
		zassert_ok(send("Wave.ebc", size, 100));
		zassert_equal(size_on_card("wave.ebc", NULL), size);
	}
	/* and one that does takes its place, with nothing left of those. The names are the same
	 * for the card. */
	size = generated("near-2.ebc", file, sizeof(file));
	zassert_ok(send("Wave.ebc", size, 0));
	zassert_equal(size_on_card("Wave.ebc", &all), size);
	zassert_equal(all, ARRAY_SIZE(files));
	check_clip(EB_EVENT_WAVE, 0, "near-2.ebc");
	nothing_odd();
}

ZTEST(pc, test_a_card_with_no_folder)
{
	size_t size = generated("near.ebc", file, sizeof(file));
	int all;

	for (size_t i = 0; i < CARD_BYTES; i += 32) {
		if (memcmp(&card_image[i], "FILE~1  ", 8) == 0 && card_image[i + 11] == 0x10) {
			card_image[i] = card_image[i - 32] = 0xe5;
			break;
		}
	}
	card_insert_again();
	zassert_equal(size_on_card("wave.ebc", &all), -1);
	zassert_equal(all, 0);
	zassert_ok(send("wave.ebc", size, 0));
	zassert_equal(size_on_card("wave.ebc", &all), size);
	zassert_equal(all, 1);
	check_clip(EB_EVENT_WAVE, 0, "near.ebc");
	nothing_odd();
}

ZTEST(pc, test_names_and_pieces_that_cannot_be)
{
	static const char *const names[] = {
		"", ".ebc", "wave", "wave.gif", ".wave.ebc", " wave.ebc", "../wave.ebc", "a/b.ebc",
		"a\\b.ebc", "a:b.ebc", "~a.ebc", "caf\xc3\xa9.ebc", "what?.ebc", "a*.ebc", "\x01.ebc",
		"a name that is a little longer than the card may have it.ebc",
	};
	size_t size = generated("near.ebc", file, sizeof(file));
	int all;

	memcpy(piece, file, size);
	for (size_t i = 0; i < ARRAY_SIZE(names); i++) {
		zassert_equal(eb_card_write(names[i], 0, size, piece, size), -EINVAL, "%s", names[i]);
	}
	zassert_equal(eb_card_write("up.ebc", 0, 0, piece, 0), -EINVAL);
	zassert_equal(eb_card_write("up.ebc", 0, size - 1, piece, size), -EINVAL);
	zassert_equal(eb_card_write("up.ebc", size + 1, size, piece, 1), -EINVAL);
	zassert_equal(eb_card_write("up.ebc", UINT32_MAX, size, piece, 100), -EINVAL);
	zassert_equal(card.writes, 0);

	/* One that does not begin at its beginning, and one that goes on in another way. */
	zassert_equal(eb_card_write("up.ebc", 100, size, piece, 100), -EINVAL);
	zassert_ok(eb_card_write("up.ebc", 0, size, piece, 512));
	zassert_equal(eb_card_write("up.ebc", 0x400, size, piece, 100), -EINVAL);
	zassert_equal(eb_card_write("up.ebc", 512, size + 1, piece, 100), -EINVAL);
	zassert_equal(eb_card_write("up-2.ebc", 512, size, piece, 100), -EINVAL);
	memcpy(piece, file + 512, size - 512);
	zassert_ok(eb_card_write("up.ebc", 512, size, piece, size - 512));
	zassert_equal(eb_card_write("up.ebc", size, size, piece, 1), -EINVAL);
	zassert_equal(size_on_card("up.ebc", &all), size);
	zassert_equal(all, ARRAY_SIZE(files) + 1);
	check_clip(EB_EVENT_UP, 0, "near.ebc");
	nothing_odd();
}

ZTEST(pc, test_a_card_that_is_full)
{
	size_t size = generated("near.ebc", file, sizeof(file));
	struct eb_card_view v;
	int left = 10;

	eb_card_get(&v);
	zassert_equal(eb_card_write("up.ebc", 0, v.free_kb * 1024, piece, 512), -ENOSPC);
	zassert_equal(size_on_card("up.ebc", NULL), -1);

	/* One that is full sooner than it said: only ten clusters of its table are free. */
	for (size_t i = 512; i < 33 * 512; i += 2) {
		if (sys_get_le16(&card_image[i]) == 0 && left-- <= 0) {
			sys_put_le16(0xffff, &card_image[i]);
		}
	}
	zassert_equal(eb_card_write("up.ebc", 0, 200000, piece, PIECE), -ENOSPC);
	zassert_equal(eb_card_write("up.ebc", PIECE, 200000, piece, PIECE), -EINVAL);
	/* What did fit is not left there. */
	left = 0;
	for (size_t i = 512; i < 33 * 512; i += 2) {
		left += sys_get_le16(&card_image[i]) == 0;
	}
	zassert_equal(left, 10);
	zassert_equal(size_on_card("up.ebc", NULL), -1);
	zassert_equal(size_on_card("near.ebc", NULL), size);
	nothing_odd();
}

ZTEST(pc, test_removing)
{
	static const char *const names[] = { "", "wave", "wave.txt", "../faces/wave.ebc", "a:wave.ebc",
					     "._near.ebc" };
	struct eb_card_view before, after;
	size_t len, size = generated("wave.ebc", file, sizeof(file));
	uint32_t starts = card.starts;
	int all;

	eb_card_get(&before);
	for (size_t i = 0; i < ARRAY_SIZE(names); i++) {
		zassert_equal(eb_card_remove(names[i]), -EINVAL, "%s", names[i]);
	}
	zassert_equal(eb_card_remove("up.ebc"), -ENOENT);
	zassert_equal(card.writes, 0);

	/* Also the one that is being shown: it ends there, and nothing is wrong with the card. */
	zassert_true(eb_card_open(EB_EVENT_WAVE, 0));
	k_msleep(5);
	zassert_not_null(eb_card_data(&len));
	zassert_ok(eb_card_remove("WAVE.ebc"));
	zassert_true(read_all(other, sizeof(other), 4096) < size);
	eb_card_again();
	zassert_equal(read_all(other, sizeof(other), 4096), 0);
	zassert_equal(card.starts, starts);
	zassert_false(eb_card_open(EB_EVENT_WAVE, 0));
	zassert_equal(size_on_card("wave.ebc", &all), -1);
	zassert_equal(all, ARRAY_SIZE(files) - 1);
	eb_card_get(&after);
	zassert_within(after.free_kb - before.free_kb, size / 1024, 1);
	zassert_equal(eb_card_remove("wave.ebc"), -ENOENT);
	check_clip(EB_EVENT_NEAR, 0, "near.ebc");
	nothing_odd();
}

ZTEST(pc, test_a_clip_that_is_shown_meanwhile)
{
	size_t size = generated("wave.ebc", file, sizeof(file)), shown = 0, len;
	const uint8_t *data;
	uint32_t starts;

	zassert_true(eb_card_open(EB_EVENT_WAVE, 0));
	for (size_t at = 0; at < size; at += PIECE) {
		size_t left = MIN(PIECE, size - at);

		memcpy(piece, file + at, left);
		zassert_ok(eb_card_write("up.ebc", at, size, piece, left));
		k_msleep(5);
		data = eb_card_data(&len);
		if (at + left < size) {
			zassert_not_null(data);
			zassert_mem_equal(data, file + shown, len);
			eb_card_used(len);
			shown += len;
		}
	}
	/* The new one takes nothing from the one that was there. */
	check_clip(EB_EVENT_WAVE, 0, "wave.ebc");
	check_clip(EB_EVENT_UP, 0, "wave.ebc");

	/* One that takes the place of the one that is shown ends it, and the card goes on. */
	starts = card.starts;
	zassert_true(eb_card_open(EB_EVENT_WAVE, 0));
	k_msleep(5);
	zassert_not_null(eb_card_data(&len));
	zassert_ok(send("wave.ebc", generated("near.ebc", file, sizeof(file)), 0));
	zassert_true(read_all(other, sizeof(other), 4096) < size);
	check_clip(EB_EVENT_WAVE, 0, "near.ebc");
	zassert_equal(card.starts, starts);
	nothing_odd();
}

ZTEST(pc, test_a_card_that_goes_away)
{
	size_t size = generated("wave.ebc", file, sizeof(file));
	uint8_t out[64];
	uint32_t all;
	size_t used;

	/* While it is written to, */
	for (int i = 1; i < 12; i += 3) {
		card.breaks_after = i;
		zassert_true(send("up.ebc", size, 0) < 0, "after %d", i);
		zassert_false(card.there);
		zassert_false(mounted());
		zassert_equal(eb_card_write("up.ebc", PIECE, size, piece, PIECE), -EINVAL);
		zassert_equal(eb_card_write("up.ebc", 0, size, piece, PIECE), -ENODEV);
		zassert_equal(eb_card_remove("wave.ebc"), -ENODEV);
		zassert_equal(eb_card_list(0, out, sizeof(out), &used, &all), -ENODEV);
		card_insert();
		/* A program that asks does not have to wait for it, */
		zassert_equal(size_on_card("up.ebc", NULL), -1);
	}
	/* nor if it was swapped for another just now. */
	card_insert();
	zassert_true(send("up.ebc", size, 0) == 0);
	card_insert();
	zassert_equal(size_on_card("up.ebc", NULL), -1);
	nothing_odd();
}

ZTEST_SUITE(pc, NULL, NULL, good_card_to_write, NULL, NULL);

/* ------------------------------------------------------------------ the display */

static uint8_t frames[2 * EB_RX_XFER_BYTES] __aligned(4);

/* Which pictures of the clips were on the display, and since when. */
static struct {
	int picture;
	uint32_t from, to;
} seen[64];
static int sights;

static bool is_shown(int picture)
{
	return memcmp(screen.rgb, pictures[picture], EB_FRAME_BYTES) == 0;
}

static void look(void)
{
	static uint32_t looked;
	uint32_t now = k_uptime_get_32();

	if (screen.writes == looked) {
		return;
	}
	looked = screen.writes;
	if (sights > 0 && seen[sights - 1].to == 0) {
		if (is_shown(seen[sights - 1].picture)) {
			return;                 /* what is new is like what was there */
		}
		seen[sights - 1].to = now;
	}
	for (size_t i = 0; i < ARRAY_SIZE(pictures); i++) {
		if (is_shown(i) && sights < ARRAY_SIZE(seen)) {
			seen[sights].picture = i;
			seen[sights].from = now;
			seen[sights++].to = 0;
			return;
		}
	}
}

/* As the stream does it. */
static void live(uint32_t ms)
{
	uint32_t until = k_uptime_get_32() + ms;

	while ((int32_t)(until - k_uptime_get_32()) > 0) {
		uint32_t wait = eb_solo_step();

		look();
		if (wait > 0) {
			k_msleep(MIN(wait, until - k_uptime_get_32()));
		}
	}
}

/* The whole display shows the robot's face as it is now. */
static bool face_is_shown(void)
{
	static uint8_t wanted[EB_FRAME_BYTES];
	struct eb_solo_view v;

	for (int i = 0; i < 100; i++) {
		if (eb_solo_step() > 0) {
			break;
		}
	}
	eb_solo_get(&v);
	eb_face_draw(v.face, 0, EB_LCD_H, wanted);
	return memcmp(wanted, screen.rgb, sizeof(wanted)) == 0;
}

static void awake(void *fixture)
{
	good_card(fixture);
	eb_solo_start(frames);
	live(300);
	zassert_true(face_is_shown());
	sights = 0;
}

static void asleep(void *fixture)
{
	ARG_UNUSED(fixture);
	eb_solo_stop();
}

/* What was seen is this clip, shown so many times, with each picture in time. */
static void check_sights(int clip, uint32_t since)
{
	int first = 0, i = 0;

	for (int c = 0; c < clip; c++) {
		first += clips[c].pictures;
	}
	zassert_equal(sights, clips[clip].pictures * clips[clip].times, "%d pictures", sights);
	for (int n = 0; n < clips[clip].times; n++) {
		for (int p = 0; p < clips[clip].pictures; p++, i++) {
			zassert_mem_equal(pictures[seen[i].picture], pictures[first + p], EB_FRAME_BYTES);
			/* It begins within a picture of the face, and a large one takes some time
			 * to come from the card. */
			zassert_between_inclusive(seen[i].from - since, 0, 90, "picture %d, %d ms late", i,
						  (int)(seen[i].from - since));
			since += clips[clip].ms[p];
		}
	}
	zassert_within(seen[i - 1].to, since + 20, 40, "it ends %d ms late", (int)(seen[i - 1].to - since));
}

ZTEST(show, test_an_answer_from_the_card)
{
	uint32_t since = k_uptime_get_32();

	notice(EB_EVENT_WAVE);
	live(1500);
	check_sights(0, since);
	zassert_true(face_is_shown());
	nothing_odd();
}

ZTEST(show, test_a_short_one_is_shown_again)
{
	bool shown[2] = { false };

	/* Both of them, sooner or later. */
	for (int i = 0; i < 40 && !(shown[0] && shown[1]); i++) {
		uint32_t since = k_uptime_get_32();
		int clip;

		sights = 0;
		notice(EB_EVENT_NEAR);
		live(2500);
		zassert_true(sights > 0);
		clip = seen[0].picture == 3 ? 1 : 2;
		check_sights(clip, since);
		zassert_true(face_is_shown());
		shown[clip - 1] = true;
	}
	zassert_true(shown[0] && shown[1], "always the same one");
	nothing_odd();
}

ZTEST(show, test_something_new_interrupts_it)
{
	notice(EB_EVENT_NEAR);
	live(400);
	sights = 0;
	notice(EB_EVENT_WAVE);
	live(1500);
	zassert_equal(sights, 3, "%d pictures", sights);
	zassert_equal(seen[0].picture, 0);

	/* Also something that has no clip: the face answers. */
	notice(EB_EVENT_NEAR);
	live(400);
	notice(EB_EVENT_CLOCKWISE);
	live(100);
	zassert_true(face_is_shown());
	nothing_odd();
}

ZTEST(show, test_clips_that_cannot_be_shown)
{
	struct eb_solo_view v;

	/* Not a clip; one that is cut short; an empty file. */
	notice(EB_EVENT_SHAKEN);
	live(200);
	zassert_equal(sights, 0);
	zassert_true(face_is_shown());
	eb_solo_get(&v);
	zassert_equal(v.face->look, EB_LOOK_DIZZY);
	notice(EB_EVENT_DOWN);
	live(500);
	zassert_equal(sights, 0);
	zassert_true(face_is_shown());
	notice(EB_EVENT_LEFT);
	live(200);
	zassert_equal(sights, 0);
	zassert_true(face_is_shown());
	nothing_odd();
}

ZTEST(show, test_a_slow_card_and_one_that_stops)
{
	uint32_t since = k_uptime_get_32();

	card.read_ms = 15;
	notice(EB_EVENT_WAVE);
	live(4000);
	zassert_equal(sights, 3);
	/* It comes late, but whole. */
	for (int i = 0; i < 3; i++) {
		zassert_equal(seen[i].picture, i);
	}
	zassert_true(seen[0].from - since > 300);
	zassert_true(face_is_shown());

	sights = 0;
	notice(EB_EVENT_WAVE);
	live(20);
	card.read_ms = 60000;
	live(3000);
	zassert_true(sights <= 1);
	zassert_true(face_is_shown(), "it waits for the card for ever");
	card.read_ms = 0;
	k_msleep(61000);

	card.breaks_after = 12;
	notice(EB_EVENT_WAVE);
	live(1500);
	zassert_true(face_is_shown());
	zassert_false(mounted());
	nothing_odd();
}

ZTEST(show, test_the_others_now_and_then)
{
	uint32_t last = 0;
	int shown = 0;

	/* With somebody around, but not all the time. */
	for (int i = 0; i < 40 && shown < 3; i++) {
		sights = 0;
		notice(EB_EVENT_UP);
		live(15000);
		if (sights > 0 && seen[sights - 1].to == 0) {
			live(1000);             /* the end of one that began just now */
		}
		for (int n = 0; n < sights; n++) {
			zassert_equal(seen[n].picture, 15);
			zassert_within(seen[n].to - seen[n].from, 700, 40);
			zassert_true(shown == 0 || seen[n].from - last > 15000);
			last = seen[n].to;
			shown++;
		}
	}
	zassert_true(shown >= 3, "only %d in ten minutes", shown);
	/* Nobody around: it falls asleep, and has no more ideas. */
	live(40000);
	sights = 0;
	live(110000);
	zassert_equal(sights, 0);
	nothing_odd();
}

ZTEST(show, test_the_display_lights_up_for_a_clip)
{
	struct eb_solo_view v = { 0 };

	for (int i = 0; i < 200 && !v.dark; i++) {
		live(1000);
		eb_solo_get(&v);
	}
	zassert_true(v.dark);
	zassert_false(screen.light);
	sights = 0;
	notice(EB_EVENT_WAVE);
	live(200);
	zassert_equal(sights, 1);
	zassert_true(screen.light, "a clip in the dark");
	live(1500);
	zassert_true(screen.light);
	zassert_true(face_is_shown());
	nothing_odd();
}

ZTEST(show, test_from_the_shell_and_the_end)
{
	eb_solo_play(EB_EVENT_WAVE);
	live(200);
	zassert_equal(sights, 1);
	zassert_equal(seen[0].picture, 0);
	eb_solo_play(EB_EVENT_UP);              /* there is none */
	live(200);
	zassert_true(face_is_shown());

	/* A program takes over in the middle of one, and leaves. */
	eb_solo_play(EB_EVENT_WAVE);
	live(100);
	eb_solo_stop();
	zassert_true(screen.whole);
	eb_solo_start(frames);
	sights = 0;
	live(1000);
	zassert_equal(sights, 0);
	zassert_true(face_is_shown());
	nothing_odd();
}

ZTEST_SUITE(show, NULL, read_pictures, awake, asleep, NULL);
