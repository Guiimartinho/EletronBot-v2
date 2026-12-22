/*
 * electronbot-cli: check the link to the robot and show a test pattern on
 * its display, with nothing else installed. The motors stay off unless
 * --enable is given, and then the joints are only held at 0 degrees.
 *
 *   electronbot-cli [--robot WHERE] check
 *   electronbot-cli [--robot WHERE] [--enable] pattern [FRAMES]
 *
 * WHERE as for eb_connect(): usb (the default), usb:VVVV:PPPP, loopback.
 * Exit status: 0 done, 1 a frame failed, 2 no robot, 3 bad arguments.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#else
#include <time.h>
#endif

#include "electronbot.h"

static uint8_t image[EB_FRAME_BYTES];

/* Wall-clock seconds from an arbitrary start. */
static double now(void)
{
#ifdef _WIN32
	return GetTickCount64() / 1000.0;
#else
	struct timespec ts;

	clock_gettime(CLOCK_MONOTONIC, &ts);
	return ts.tv_sec + ts.tv_nsec / 1e9;
#endif
}

/* Eight colour bars, with a white line that moves down a row per frame. */
static void draw_pattern(int t)
{
	static const uint8_t bars[8][3] = {
		{ 255, 255, 255 }, { 255, 255, 0 }, { 0, 255, 255 }, { 0, 255, 0 },
		{ 255, 0, 255 },   { 255, 0, 0 },   { 0, 0, 255 },   { 0, 0, 0 },
	};

	for (int y = 0; y < EB_LCD_HEIGHT; y++) {
		for (int x = 0; x < EB_LCD_WIDTH; x++) {
			uint8_t *px = image + 3 * (y * EB_LCD_WIDTH + x);
			const uint8_t *c = bars[x * 8 / EB_LCD_WIDTH];

			if (y == t % EB_LCD_HEIGHT) {
				c = bars[0];
			}
			memcpy(px, c, 3);
		}
	}
}

static void print_joints(eb_robot *bot)
{
	float j[EB_JOINT_COUNT];

	eb_get_joints(bot, j);
	printf("joints (deg): j1 %.1f, j2 %.1f, j3 %.1f, j4 %.1f, j5 %.1f, j6 %.1f\n"
	       "  (j1 head, j2 left arm roll, j3 left arm pitch, j4 right arm roll,\n"
	       "   j5 right arm pitch, j6 body)\n",
	       j[0], j[1], j[2], j[3], j[4], j[5]);
}

static void print_bits(const char *what, int bits)
{
	if (bits == 0) {
		return;
	}
	printf("%s:", what);
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		if (bits & (1 << j)) {
			printf(" j%d", j + 1);
		}
	}
	printf("\n");
}

static void print_health(eb_robot *bot)
{
	int blocked, missing;

	/* The original firmware says nothing of this. */
	if (eb_get_health(bot, &blocked, &missing, NULL) == EB_OK) {
		print_bits("servos that do not answer", missing);
		print_bits("blocked joints", blocked);
	}
}

static int run_check(eb_robot *bot, int enable)
{
	const float zero[EB_JOINT_COUNT] = { 0 };
	int r;

	memset(image, 0, sizeof(image));
	eb_set_image(bot, image);
	eb_set_joints(bot, zero, enable);
	r = eb_sync(bot);
	if (r == EB_OK) {
		r = eb_wait(bot);
	}
	if (r != EB_OK) {
		printf("FAIL: the frame did not go out: %s (%s)\n", eb_strerror(r), eb_last_error(bot));
		return 1;
	}
	printf("ok: one frame sent, the robot answered\n");
	print_joints(bot);
	print_health(bot);
	return 0;
}

static int run_pattern(eb_robot *bot, int frames, int enable)
{
	const float zero[EB_JOINT_COUNT] = { 0 };
	double start = now();
	double seconds;
	int r = EB_OK;

	eb_set_joints(bot, zero, enable);
	for (int t = 0; t < frames && r == EB_OK; t++) {
		draw_pattern(t);
		eb_set_image(bot, image);
		r = eb_sync(bot);
	}
	if (r == EB_OK) {
		r = eb_wait(bot);
	}
	if (r != EB_OK) {
		printf("FAIL after %u frames: %s (%s)\n", (unsigned int)eb_frames(bot),
		       eb_strerror(r), eb_last_error(bot));
		return 1;
	}
	seconds = now() - start;
	printf("ok: %u frames", (unsigned int)eb_frames(bot));
	if (seconds > 0.05) {
		printf(" in %.1f s (%.0f per second)", seconds, eb_frames(bot) / seconds);
	}
	printf("\n");
	print_joints(bot);
	print_health(bot);
	return 0;
}

static int usage(void)
{
	fprintf(stderr,
		"usage: electronbot-cli [--robot WHERE] [--enable] check\n"
		"       electronbot-cli [--robot WHERE] [--enable] pattern [FRAMES]\n"
		"WHERE: usb (default), usb:VVVV:PPPP or loopback\n");
	return 3;
}

int main(int argc, char **argv)
{
	const char *where = NULL;
	const char *command = NULL;
	int enable = 0;
	int frames = 150;
	eb_robot *bot;
	int r;

	for (int i = 1; i < argc; i++) {
		if (strcmp(argv[i], "--robot") == 0 && i + 1 < argc) {
			where = argv[++i];
		} else if (strcmp(argv[i], "--enable") == 0) {
			enable = 1;
		} else if (command == NULL && argv[i][0] != '-') {
			command = argv[i];
		} else if (command != NULL && strcmp(command, "pattern") == 0 && argv[i][0] != '-') {
			frames = atoi(argv[i]);
		} else {
			return usage();
		}
	}
	if (command == NULL || frames <= 0 ||
	    (strcmp(command, "check") != 0 && strcmp(command, "pattern") != 0)) {
		return usage();
	}

	printf("ElectronBot SDK %s\n", eb_version());
	bot = eb_new();
	if (bot == NULL) {
		fprintf(stderr, "out of memory\n");
		return 2;
	}
	r = eb_connect(bot, where);
	if (r != EB_OK) {
		printf("FAIL: %s: %s\n", eb_strerror(r), eb_last_error(bot));
		eb_free(bot);
		return 2;
	}
	r = strcmp(command, "check") == 0 ? run_check(bot, enable)
					  : run_pattern(bot, frames, enable);
	eb_free(bot);
	return r;
}
