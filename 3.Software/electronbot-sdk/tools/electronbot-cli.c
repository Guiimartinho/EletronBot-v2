/*
 * electronbot-cli: check the link to the robot and show a test pattern on
 * its display, with nothing else installed. The motors stay off unless
 * --enable is given, and then the joints are only held at 0 degrees.
 *
 *   electronbot-cli [--robot WHERE] check
 *   electronbot-cli [--robot WHERE] [--enable] pattern [FRAMES]
 *   electronbot-cli [--robot WHERE] senses [SECONDS]
 *
 * WHERE as for eb_connect(): usb (the default), usb:VVVV:PPPP, loopback.
 * Exit status: 0 done, 1 a frame failed or a sensor does not answer, 2 no
 * robot, 3 bad arguments.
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

static void rest_ms(int ms)
{
#ifdef _WIN32
	Sleep((DWORD)ms);
#else
	struct timespec ts = { ms / 1000, ms % 1000 * 1000000L };

	nanosleep(&ts, NULL);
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

/* Whether both sensors answer. */
static int print_sensors(int sensors)
{
	printf("gesture sensor: %s, motion sensor: %s\n",
	       sensors & EB_SENSOR_GESTURES ? "ok" : "no answer",
	       sensors & EB_SENSOR_MOTION ? "ok" : "no answer");
	return sensors == (EB_SENSOR_GESTURES | EB_SENSOR_MOTION);
}

static void print_health(eb_robot *bot)
{
	int blocked, missing, sensors;

	/* The original firmware says nothing of this. */
	if (eb_get_health(bot, &blocked, &missing, NULL) == EB_OK) {
		print_bits("servos that do not answer", missing);
		print_bits("blocked joints", blocked);
	}
	if (eb_get_senses(bot, NULL, NULL, NULL, NULL, &sensors) == EB_OK) {
		print_sensors(sensors);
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

/* One frame, with the motors off. */
static int one_frame(eb_robot *bot)
{
	int r = eb_sync(bot);

	return r == EB_OK ? eb_wait(bot) : r;
}

static void print_accel(eb_robot *bot)
{
	float a[3];

	eb_get_senses(bot, NULL, NULL, NULL, a, NULL);
	printf("  acceleration: %.2f g forwards, %.2f to its left, %.2f up%s\n", a[0], a[1], a[2],
	       a[0] * a[0] + a[1] * a[1] < 0.04f && a[2] > 0.8f && a[2] < 1.2f ? " (standing still)" : "");
}

/* What the robot notices, as it happens. */
static int run_senses(eb_robot *bot, int seconds)
{
	/* The emulated robot has nobody around: it is told what to notice, twice a second. */
	static const int script[] = { EB_EVENT_WAVE, EB_EVENT_PICKED_UP, EB_EVENT_PUT_DOWN };
	const float zero[EB_JOINT_COUNT] = { 0 };
	int event, count, held, before, sensors, seen = 0;
	size_t told = 0;
	double start, t = 0.0, said = 0.0;
	int r;

	eb_set_image(bot, image);
	eb_set_joints(bot, zero, 0);
	r = one_frame(bot);
	if (r == EB_OK && eb_get_senses(bot, NULL, &before, NULL, NULL, &sensors) != EB_OK) {
		printf("FAIL: this robot's firmware does not read its sensors\n");
		return 1;
	}
	if (r == EB_OK) {
		sensors = print_sensors(sensors);
		print_accel(bot);
		printf("for %d s: pass a hand in front of its chest, lift it, shake it, put it down\n", seconds);
	}
	start = now();
	while (r == EB_OK && (t = now() - start) < seconds) {
		if (told < sizeof(script) / sizeof(script[0]) && t > 0.5 * (told + 1) &&
		    eb_loopback_notice(bot, script[told]) == EB_OK) {
			told++;
		}
		r = one_frame(bot);
		eb_get_senses(bot, &event, &count, &held, NULL, NULL);
		if (r == EB_OK && count != before) {
			before = count;
			seen++;
			printf("  %.1f s: ", t);
			for (const char *c = eb_event_name(event); *c != '\0'; c++) {
				putchar(*c == '_' ? ' ' : *c);
			}
			printf("%s\n", held ? " (in somebody's hands)" : "");
		} else if (r == EB_OK && t - said >= 2.0) {
			said = t;       /* to see which way is up */
			print_accel(bot);
		}
		fflush(stdout);
		rest_ms(30);
	}
	if (r != EB_OK) {
		printf("FAIL: %s (%s)\n", eb_strerror(r), eb_last_error(bot));
		return 1;
	}
	printf("%s: it noticed %d things\n", sensors ? "ok" : "FAIL: a sensor does not answer", seen);
	return sensors ? 0 : 1;
}

static int usage(void)
{
	fprintf(stderr,
		"usage: electronbot-cli [--robot WHERE] [--enable] check\n"
		"       electronbot-cli [--robot WHERE] [--enable] pattern [FRAMES]\n"
		"       electronbot-cli [--robot WHERE] senses [SECONDS]\n"
		"WHERE: usb (default), usb:VVVV:PPPP or loopback\n");
	return 3;
}

int main(int argc, char **argv)
{
	const char *where = NULL;
	const char *command = NULL;
	int enable = 0;
	int number = 0;
	eb_robot *bot;
	int r;

	for (int i = 1; i < argc; i++) {
		if (strcmp(argv[i], "--robot") == 0 && i + 1 < argc) {
			where = argv[++i];
		} else if (strcmp(argv[i], "--enable") == 0) {
			enable = 1;
		} else if (command == NULL && argv[i][0] != '-') {
			command = argv[i];
		} else if (command != NULL && strcmp(command, "check") != 0 && number == 0 &&
			   atoi(argv[i]) > 0) {
			number = atoi(argv[i]);
		} else {
			return usage();
		}
	}
	if (command == NULL || (strcmp(command, "check") != 0 && strcmp(command, "pattern") != 0 &&
				strcmp(command, "senses") != 0)) {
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
	if (strcmp(command, "check") == 0) {
		r = run_check(bot, enable);
	} else if (strcmp(command, "pattern") == 0) {
		r = run_pattern(bot, number > 0 ? number : 150, enable);
	} else {
		r = run_senses(bot, number > 0 ? number : 30);
	}
	eb_free(bot);
	return r;
}
