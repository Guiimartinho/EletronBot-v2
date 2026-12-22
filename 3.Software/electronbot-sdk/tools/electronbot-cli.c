/*
 * electronbot-cli: check the link to the robot, show a test pattern on its
 * display, look after the clips on its microSD card and put a new firmware in
 * it, with nothing else installed. The motors stay off unless --enable is
 * given, and then the joints are only held at 0 degrees.
 *
 *   electronbot-cli [--robot WHERE] check
 *   electronbot-cli [--robot WHERE] [--enable] pattern [FRAMES]
 *   electronbot-cli [--robot WHERE] senses [SECONDS]
 *   electronbot-cli [--robot WHERE] clips
 *   electronbot-cli [--robot WHERE] send FILE [NAME]
 *   electronbot-cli [--robot WHERE] remove NAME
 *   electronbot-cli [--robot WHERE] update FIRMWARE
 *
 * WHERE as for eb_connect(): usb (the default), usb:VVVV:PPPP, loopback.
 * Exit status: 0 done, 1 the robot could not do it or a sensor does not
 * answer, 2 no robot, 3 bad arguments.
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

/* "picked_up" as "picked up". */
static void print_event(int event)
{
	for (const char *c = eb_event_name(event); *c != '\0'; c++) {
		putchar(*c == '_' ? ' ' : *c);
	}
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
	int major, minor, patch;

	if (eb_get_firmware(bot, &major, &minor, &patch) == EB_OK) {
		printf("firmware %d.%d.%d\n", major, minor, patch);
	}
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
			print_event(event);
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

static int failed(eb_robot *bot, int r)
{
	printf("FAIL: %s: %s\n", eb_strerror(r), eb_last_error(bot));
	return 1;
}

/* The clips on the robot's card. */
static int run_clips(eb_robot *bot)
{
	struct eb_clip *clips = NULL;
	uint32_t size_kb, free_kb;
	int r = eb_get_card(bot, &size_kb, &free_kb);
	int all = 0;

	if (r == EB_OK) {
		printf("a card of %.1f MB, %.1f MB free\n", size_kb / 1024.0, free_kb / 1024.0);
		all = r = eb_list_clips(bot, NULL, 0);
	}
	if (all > 0) {
		clips = calloc((size_t)all, sizeof(*clips));
		r = clips == NULL ? EB_ERR_NO_MEMORY : eb_list_clips(bot, clips, all);
	}
	if (r < 0) {
		free(clips);
		return failed(bot, r);
	}
	for (int i = 0; i < all && i < r; i++) {
		printf("  %-32s %8.1f KB  ", clips[i].name, clips[i].size / 1024.0);
		if (clips[i].event == EB_EVENT_NONE) {
			printf("now and then\n");
		} else {
			print_event(clips[i].event);
			printf("\n");
		}
	}
	printf("%d clip%s\n", r, r == 1 ? "" : "s");
	free(clips);
	return 0;
}

/* The whole of a file, or NULL. */
static uint8_t *read_file(const char *path, size_t *size)
{
	FILE *f = fopen(path, "rb");
	uint8_t *data = NULL;
	long end;

	if (f == NULL) {
		return NULL;
	}
	if (fseek(f, 0, SEEK_END) == 0 && (end = ftell(f)) > 0 && fseek(f, 0, SEEK_SET) == 0) {
		*size = (size_t)end;
		data = malloc(*size);
		if (data != NULL && fread(data, 1, *size, f) != *size) {
			free(data);
			data = NULL;
		}
	}
	fclose(f);
	return data;
}

/* Put a clip on the robot's card, with its file's name if there is no other. */
static int run_send(eb_robot *bot, const char *path, const char *name)
{
	size_t size = 0;
	uint8_t *data = read_file(path, &size);
	double start = now();
	double seconds;
	int r;

	if (data == NULL) {
		printf("FAIL: cannot read %s\n", path);
		return 1;
	}
	if (name == NULL) {
		name = path;
		for (const char *c = path; *c != '\0'; c++) {
			if (*c == '/' || *c == '\\') {
				name = c + 1;
			}
		}
	}
	r = eb_send_clip(bot, name, data, size);
	free(data);
	if (r != EB_OK) {
		return failed(bot, r);
	}
	seconds = now() - start;
	printf("ok: %s, %.1f KB", name, size / 1024.0);
	if (seconds > 0.05) {
		printf(" in %.1f s", seconds);
	}
	printf("\n");
	return run_clips(bot);
}

static int run_remove(eb_robot *bot, const char *name)
{
	int r = eb_remove_clip(bot, name);

	if (r != EB_OK) {
		return failed(bot, r);
	}
	printf("ok: %s is gone\n", name);
	return run_clips(bot);
}

static void print_version(const char *what, const int v[3])
{
	printf("%s %d.%d.%d", what, v[0], v[1], v[2]);
}

/* Put a new firmware in the robot. */
static int run_update(eb_robot *bot, const char *path)
{
	size_t size = 0;
	uint8_t *data = read_file(path, &size);
	double start = now();
	int v[3];
	int r;

	if (data == NULL) {
		printf("FAIL: cannot read %s\n", path);
		return 1;
	}
	if (eb_get_firmware(bot, &v[0], &v[1], &v[2]) == EB_OK) {
		print_version("the robot has", v);
		printf("\n");
	}
	if (eb_firmware_file(data, size, &v[0], &v[1], &v[2]) == EB_OK) {
		print_version("sending it", v);
		printf(", %.1f KB; then it restarts. This takes half a minute or so: leave it "
		       "plugged in\n", size / 1024.0);
	}
	fflush(stdout);
	r = eb_update(bot, data, size);
	free(data);
	if (r == EB_OK) {
		r = eb_get_firmware(bot, &v[0], &v[1], &v[2]);
	}
	if (r != EB_OK) {
		return failed(bot, r);
	}
	print_version("ok: the robot runs", v);
	printf(" (%.0f s)\n", now() - start);
	return 0;
}

static int usage(void)
{
	fprintf(stderr,
		"usage: electronbot-cli [--robot WHERE] [--enable] check\n"
		"       electronbot-cli [--robot WHERE] [--enable] pattern [FRAMES]\n"
		"       electronbot-cli [--robot WHERE] senses [SECONDS]\n"
		"       electronbot-cli [--robot WHERE] clips\n"
		"       electronbot-cli [--robot WHERE] send FILE [NAME]\n"
		"       electronbot-cli [--robot WHERE] remove NAME\n"
		"       electronbot-cli [--robot WHERE] update FIRMWARE\n"
		"WHERE: usb (default), usb:VVVV:PPPP or loopback\n"
		"FILE: a clip, made with python/ebclip.py. NAME says when the robot shows it:\n"
		"wave.ebc and wave-2.ebc when somebody waves, and so on; any other, now and then\n"
		"FIRMWARE: what its build makes for this, zephyr.signed.bin\n");
	return 3;
}

/* The commands, and how many more words each takes. */
static const struct {
	const char *name;
	int least, most;
} commands[] = {
	{ "check", 0, 0 }, { "pattern", 0, 1 }, { "senses", 0, 1 },
	{ "clips", 0, 0 }, { "send", 1, 2 },    { "remove", 1, 1 },
	{ "update", 1, 1 },
};

/* The number in a word, `other` with no word; 0 if it is no number above 0. */
static int number(const char *word, int other)
{
	return word == NULL ? other : atoi(word) > 0 ? atoi(word) : 0;
}

int main(int argc, char **argv)
{
	const char *where = NULL;
	const char *command = NULL;
	const char *words[2] = { NULL, NULL };
	int count = 0;
	int known = 0;
	int enable = 0;
	eb_robot *bot;
	int r;

	for (int i = 1; i < argc; i++) {
		if (strcmp(argv[i], "--robot") == 0 && i + 1 < argc) {
			where = argv[++i];
		} else if (strcmp(argv[i], "--enable") == 0) {
			enable = 1;
		} else if (argv[i][0] == '-') {
			return usage();
		} else if (command == NULL) {
			command = argv[i];
		} else if (count < 2) {
			words[count++] = argv[i];
		} else {
			return usage();
		}
	}
	for (size_t c = 0; c < sizeof(commands) / sizeof(commands[0]); c++) {
		if (command != NULL && strcmp(command, commands[c].name) == 0) {
			known = count >= commands[c].least && count <= commands[c].most;
		}
	}
	if (!known || ((strcmp(command, "pattern") == 0 || strcmp(command, "senses") == 0) &&
		       number(words[0], 1) == 0)) {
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
		r = run_pattern(bot, number(words[0], 150), enable);
	} else if (strcmp(command, "senses") == 0) {
		r = run_senses(bot, number(words[0], 30));
	} else if (strcmp(command, "clips") == 0) {
		r = run_clips(bot);
	} else if (strcmp(command, "send") == 0) {
		r = run_send(bot, words[0], words[1]);
	} else if (strcmp(command, "remove") == 0) {
		r = run_remove(bot, words[0]);
	} else {
		r = run_update(bot, words[0]);
	}
	eb_free(bot);
	return r;
}
