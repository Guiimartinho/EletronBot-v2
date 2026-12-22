/*
 * The robot handle: what the next frame holds, a thread that sends frames,
 * and the C interface of electronbot.h.
 *
 * eb_sync() copies the image and the extra block into the frame in flight
 * and wakes the sender thread; the copies the caller writes to stay as they
 * are, so a face set once shows in every frame. Only one frame is in flight:
 * eb_sync() first waits for the one before.
 *
 * Messages go out from the thread that asks. They and the frames take turns, so
 * neither a long file nor a program that sends frames as fast as it can keeps
 * the other waiting. While the robot restarts with a new firmware, it is the turn
 * of the thread that sent it.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "eb_internal.h"
#include "eb_thread.h"

struct eb_robot {
	eb_mutex lock;
	eb_cond changed;
	eb_thread sender;
	struct eb_transport t;
	struct eb_timing timing;
	int open;          /* a transport is open and the sender runs */
	int connected;     /* the robot answers; cleared when it goes away */
	int busy;          /* a frame is in flight */
	int asking;        /* a message is, or the robot restarts */
	int syncs, askers; /* how many threads wait to send one, or the other */
	int asked_last;    /* the last thing sent was a message */
	uint16_t number;   /* of the last message */
	size_t file_size;  /* of the clip or firmware that is being sent; 0: none is */
	size_t file_sent;  /* and how much of it has gone */
	int closing;       /* nothing else goes out */
	int quit;          /* the sender should stop */
	int result;        /* of the last frame sent */
	uint32_t frames;
	char error[320];
	uint8_t status[EB_EXTRA_BYTES];     /* the robot's last status block */
	uint8_t compat_rx[EB_EXTRA_BYTES];  /* AHK_GetExtraData()'s buffer */
	uint8_t extra[EB_EXTRA_BYTES];      /* for the next frame */
	uint8_t tx_extra[EB_EXTRA_BYTES];   /* in flight */
	uint8_t image[EB_FRAME_BYTES];      /* for the next frame */
	uint8_t tx_image[EB_FRAME_BYTES];   /* in flight */
};

const char *eb_version(void)
{
	return EB_VERSION;
}

const char *eb_strerror(int result)
{
	switch (result) {
	case EB_OK:
		return "ok";
	case EB_ERR_INVALID:
		return "invalid argument";
	case EB_ERR_NO_MEMORY:
		return "out of memory";
	case EB_ERR_NOT_FOUND:
		return "no robot found";
	case EB_ERR_ACCESS:
		return "no permission to open the robot";
	case EB_ERR_BUSY:
		return "the robot is in use by another program";
	case EB_ERR_DRIVER:
		return "the robot's USB driver is not usable";
	case EB_ERR_TIMEOUT:
		return "the robot did not answer in time";
	case EB_ERR_IO:
		return "USB transfer failed";
	case EB_ERR_DISCONNECTED:
		return "the robot was disconnected";
	case EB_ERR_NOT_CONNECTED:
		return "not connected";
	case EB_ERR_NOT_SUPPORTED:
		return "not supported";
	case EB_ERR_NO_CARD:
		return "no microSD card in the robot";
	case EB_ERR_NO_CLIP:
		return "no such clip on the card";
	case EB_ERR_CARD_FULL:
		return "the card is full";
	case EB_ERR_CARD:
		return "the card failed";
	case EB_ERR_FIRMWARE:
		return "the robot kept the firmware it had";
	default:
		return "unknown error";
	}
}

eb_robot *eb_new(void)
{
	eb_robot *bot = calloc(1, sizeof(*bot));

	if (bot != NULL) {
		eb_mutex_init(&bot->lock);
		eb_cond_init(&bot->changed);
	}
	return bot;
}

void eb_free(eb_robot *bot)
{
	if (bot == NULL) {
		return;
	}
	eb_disconnect(bot);
	eb_cond_destroy(&bot->changed);
	eb_mutex_destroy(&bot->lock);
	free(bot);
}

static EB_THREAD_FN(sender)
{
	eb_robot *bot = arg;
	uint8_t status[EB_STATUS_BYTES];

	eb_mutex_lock(&bot->lock);
	for (;;) {
		int r;

		while (!bot->busy && !bot->quit) {
			eb_cond_wait(&bot->changed, &bot->lock);
		}
		if (!bot->busy) {
			break;
		}
		/* The tx buffers are not touched while busy: send unlocked. */
		eb_mutex_unlock(&bot->lock);
		r = eb_protocol_send_frame(&bot->t, bot->tx_image, bot->tx_extra, status,
					   &bot->timing);
		eb_mutex_lock(&bot->lock);

		if (r == EB_OK) {
			memcpy(bot->status, status, sizeof(status));
			bot->frames++;
		} else {
			snprintf(bot->error, sizeof(bot->error), "frame %u: %s",
				 (unsigned int)bot->frames + 1, eb_strerror(r));
			if (r == EB_ERR_DISCONNECTED) {
				bot->connected = 0;
			}
		}
		bot->result = r;
		bot->busy = 0;
		eb_cond_broadcast(&bot->changed);
	}
	eb_mutex_unlock(&bot->lock);
	return EB_THREAD_DONE;
}

int eb_connect_transport(eb_robot *bot, const struct eb_transport *t,
			 const struct eb_timing *timing)
{
	static const struct eb_timing defaults = EB_TIMING_DEFAULT;

	if (bot == NULL || t == NULL) {
		return EB_ERR_INVALID;
	}
	if (bot->open) {
		eb_disconnect(bot);
	}
	bot->t = *t;
	bot->timing = timing != NULL ? *timing : defaults;
	bot->connected = 1;
	bot->busy = 0;
	bot->asking = 0;
	bot->asked_last = 0;
	bot->closing = 0;
	bot->quit = 0;
	bot->result = EB_OK;
	bot->frames = 0;
	bot->error[0] = '\0';
	memset(bot->status, 0, sizeof(bot->status));
	if (eb_thread_start(&bot->sender, sender, bot) != 0) {
		bot->t.close(bot->t.ctx);
		bot->connected = 0;
		snprintf(bot->error, sizeof(bot->error), "could not start the sender thread");
		return EB_ERR_NO_MEMORY;
	}
	bot->open = 1;
	return EB_OK;
}

static int parse_usb_ids(const char *s, uint16_t *vid, uint16_t *pid)
{
	char *end;
	unsigned long v = strtoul(s, &end, 16);
	unsigned long p;

	if (end == s || *end != ':' || v > 0xffff) {
		return -1;
	}
	s = end + 1;
	p = strtoul(s, &end, 16);
	if (end == s || *end != '\0' || p > 0xffff) {
		return -1;
	}
	*vid = (uint16_t)v;
	*pid = (uint16_t)p;
	return 0;
}

/* $ELECTRONBOT_ROBOT, or NULL. On Windows from the process environment
 * itself: this DLL has its own C runtime, whose copy of the environment
 * does not see what the program sets after loading it. */
static const char *robot_from_environment(char *buf, size_t size)
{
#ifdef _WIN32
	DWORD n = GetEnvironmentVariableA("ELECTRONBOT_ROBOT", buf, (DWORD)size);

	return n > 0 && n < size ? buf : NULL;
#else
	const char *value = getenv("ELECTRONBOT_ROBOT");

	if (value == NULL || value[0] == '\0') {
		return NULL;
	}
	snprintf(buf, size, "%s", value);
	return buf;
#endif
}

int eb_connect(eb_robot *bot, const char *where)
{
	struct eb_transport t = { 0 };
	uint16_t vid = EB_USB_VID, pid = EB_USB_PID;
	char from_env[256];
	int r;

	if (bot == NULL) {
		return EB_ERR_INVALID;
	}
	if (where == NULL || where[0] == '\0') {
		where = robot_from_environment(from_env, sizeof(from_env));
		if (where == NULL) {
			where = "usb";
		}
	}
	if (bot->open) {
		eb_disconnect(bot);
	}
	bot->error[0] = '\0';

	if (strcmp(where, "loopback") == 0) {
		r = eb_loopback_open(&t, bot->error, sizeof(bot->error));
	} else if (strcmp(where, "usb") == 0 ||
		   (strncmp(where, "usb:", 4) == 0 && parse_usb_ids(where + 4, &vid, &pid) == 0)) {
#ifdef EB_WITH_LIBUSB
		r = eb_usb_open(&t, vid, pid, bot->error, sizeof(bot->error));
#else
		snprintf(bot->error, sizeof(bot->error),
			 "this build of the SDK has no USB support (built without libusb)");
		r = EB_ERR_NOT_SUPPORTED;
#endif
	} else {
		snprintf(bot->error, sizeof(bot->error),
			 "unknown robot \"%.200s\": use usb, usb:VVVV:PPPP or loopback", where);
		r = EB_ERR_INVALID;
	}
	if (r != EB_OK) {
		return r;
	}
	return eb_connect_transport(bot, &t, NULL);
}

static int wait_locked(eb_robot *bot)
{
	while (bot->busy) {
		eb_cond_wait(&bot->changed, &bot->lock);
	}
	return bot->result;
}

int eb_disconnect(eb_robot *bot)
{
	if (bot == NULL) {
		return EB_ERR_INVALID;
	}
	eb_mutex_lock(&bot->lock);
	if (!bot->open) {
		eb_mutex_unlock(&bot->lock);
		return EB_ERR_NOT_CONNECTED;
	}
	bot->closing = 1;
	eb_cond_broadcast(&bot->changed);
	while (bot->busy || bot->asking) {
		eb_cond_wait(&bot->changed, &bot->lock);
	}
	bot->quit = 1;
	eb_cond_broadcast(&bot->changed);
	eb_mutex_unlock(&bot->lock);

	eb_thread_join(bot->sender);
	eb_mutex_lock(&bot->lock);
	bot->t.close(bot->t.ctx);
	memset(&bot->t, 0, sizeof(bot->t));
	bot->open = 0;
	bot->connected = 0;
	eb_mutex_unlock(&bot->lock);
	return EB_OK;
}

int eb_is_connected(const eb_robot *bot)
{
	return bot != NULL && bot->open && bot->connected;
}

const char *eb_last_error(const eb_robot *bot)
{
	return bot != NULL ? bot->error : "no robot handle";
}

int eb_set_image(eb_robot *bot, const uint8_t *rgb)
{
	if (bot == NULL || rgb == NULL) {
		return EB_ERR_INVALID;
	}
	eb_mutex_lock(&bot->lock);
	memcpy(bot->image, rgb, sizeof(bot->image));
	eb_mutex_unlock(&bot->lock);
	return EB_OK;
}

int eb_set_joints(eb_robot *bot, const float angles[EB_JOINT_COUNT], int enable)
{
	if (bot == NULL || angles == NULL) {
		return EB_ERR_INVALID;
	}
	eb_mutex_lock(&bot->lock);
	eb_extra_pack(bot->extra, angles, enable);
	eb_mutex_unlock(&bot->lock);
	return EB_OK;
}

int eb_set_hold(eb_robot *bot, float seconds)
{
	if (bot == NULL || !(seconds >= 0.0f && seconds <= 25.5f)) {
		return EB_ERR_INVALID;
	}
	eb_mutex_lock(&bot->lock);
	bot->extra[EB_EXTRA_MARK_AT] = EB_EXTRA_MARK;
	/* A time too short for one step is the shortest one, not for ever. */
	bot->extra[EB_EXTRA_HOLD_AT] = seconds > 0.0f && seconds < 0.1f ?
				       1 : (uint8_t)(seconds * 10.0f + 0.5f);
	eb_mutex_unlock(&bot->lock);
	return EB_OK;
}

int eb_get_health(eb_robot *bot, int *blocked, int *missing, int *parked)
{
	int r = EB_ERR_NOT_SUPPORTED;

	if (bot == NULL) {
		return EB_ERR_INVALID;
	}
	eb_mutex_lock(&bot->lock);
	if (bot->status[EB_EXTRA_MARK_AT] == EB_EXTRA_MARK) {
		uint8_t flags = bot->status[EB_STATUS_FLAGS_AT];

		if (blocked != NULL) {
			*blocked = flags & EB_STATUS_JOINTS;
		}
		if (missing != NULL) {
			*missing = bot->status[EB_STATUS_MISSING_AT] & EB_STATUS_JOINTS;
		}
		if (parked != NULL) {
			*parked = (flags & EB_STATUS_PARKED) != 0;
		}
		r = EB_OK;
	}
	eb_mutex_unlock(&bot->lock);
	return r;
}

int eb_get_senses(eb_robot *bot, int *event, int *count, int *held, float accel[3], int *sensors)
{
	int r = EB_ERR_NOT_SUPPORTED;

	if (bot == NULL) {
		return EB_ERR_INVALID;
	}
	eb_mutex_lock(&bot->lock);
	if (bot->status[EB_EXTRA_MARK_AT] == EB_EXTRA_MARK) {
		uint8_t missing = bot->status[EB_STATUS_MISSING_AT];

		if (event != NULL) {
			*event = bot->status[EB_STATUS_EVENT_AT] & 0x0F;
		}
		if (count != NULL) {
			*count = bot->status[EB_STATUS_EVENT_AT] >> 4;
		}
		if (held != NULL) {
			*held = (bot->status[EB_STATUS_FLAGS_AT] & EB_STATUS_HELD) != 0;
		}
		for (int i = 0; accel != NULL && i < 3; i++) {
			accel[i] = (int8_t)bot->status[EB_STATUS_ACCEL_AT + i] / 64.0f;
		}
		if (sensors != NULL) {
			*sensors = (missing & EB_STATUS_NO_GESTURES ? 0 : EB_SENSOR_GESTURES) |
				   (missing & EB_STATUS_NO_MOTION ? 0 : EB_SENSOR_MOTION);
		}
		r = EB_OK;
	}
	eb_mutex_unlock(&bot->lock);
	return r;
}

const char *eb_event_name(int event)
{
	static const char *const names[] = {
		"", "up", "down", "left", "right", "near", "away", "clockwise",
		"counterclockwise", "wave", "picked_up", "put_down", "shaken",
	};

	return event >= 0 && event < (int)(sizeof(names) / sizeof(names[0])) ? names[event] : "";
}

/* Wait until this thread may send a message. After EB_OK, end_turn(). */
static int take_turn(eb_robot *bot)
{
	int r = EB_OK;

	eb_mutex_lock(&bot->lock);
	bot->askers++;
	while (!bot->closing &&
	       (bot->busy || bot->asking || (bot->syncs > 0 && bot->asked_last))) {
		eb_cond_wait(&bot->changed, &bot->lock);
	}
	bot->askers--;
	if (!bot->open || !bot->connected || bot->closing) {
		r = EB_ERR_NOT_CONNECTED;
	} else if (bot->t.release < EB_RELEASE_MESSAGES) {
		snprintf(bot->error, sizeof(bot->error),
			 "this needs this project's firmware in the robot, 3.1 or later");
		r = EB_ERR_NOT_SUPPORTED;
	} else {
		bot->asking = bot->asked_last = 1;
	}
	eb_cond_broadcast(&bot->changed);
	eb_mutex_unlock(&bot->lock);
	return r;
}

static void end_turn(eb_robot *bot, int connected)
{
	eb_mutex_lock(&bot->lock);
	bot->asking = 0;
	bot->connected = connected;
	eb_cond_broadcast(&bot->changed);
	eb_mutex_unlock(&bot->lock);
}

/* Send a message and get its answer, in this thread's turn. If the robot does not do what it
 * asks for, the error says why. */
static int ask_now(eb_robot *bot, const struct eb_message *message, struct eb_answer *answer)
{
	static const int results[] = {
		[EB_ANSWER_OK] = EB_OK,
		[EB_ANSWER_UNKNOWN] = EB_ERR_NOT_SUPPORTED,
		[EB_ANSWER_WRONG] = EB_ERR_INVALID,
		[EB_ANSWER_NO_CARD] = EB_ERR_NO_CARD,
		[EB_ANSWER_NOT_FOUND] = EB_ERR_NO_CLIP,
		[EB_ANSWER_FULL] = EB_ERR_CARD_FULL,
		[EB_ANSWER_FAILED] = EB_ERR_CARD,
	};
	int r = eb_protocol_ask(&bot->t, message, ++bot->number, answer, &bot->timing);

	if (r == EB_OK) {
		r = answer->result < (int)(sizeof(results) / sizeof(results[0])) ?
		    results[answer->result] : EB_ERR_IO;
	}
	bot->error[0] = '\0';
	if (r != EB_OK && message->name != NULL) {
		snprintf(bot->error, sizeof(bot->error), "%.60s", message->name);
	}
	return r;
}

static int ask(eb_robot *bot, const struct eb_message *message, struct eb_answer *answer)
{
	int r = take_turn(bot);

	if (r == EB_OK) {
		r = ask_now(bot, message, answer);
		end_turn(bot, r != EB_ERR_DISCONNECTED);
	}
	return r;
}

int eb_get_firmware(eb_robot *bot, int *major, int *minor, int *patch)
{
	const struct eb_message message = { .what = EB_MESSAGE_ABOUT };
	struct eb_answer answer;
	int r = bot != NULL ? ask(bot, &message, &answer) : EB_ERR_INVALID;

	if (r == EB_OK) {
		eb_version_parts(eb_answer_value(&answer, 1), major, minor, patch);
	}
	return r;
}

int eb_get_card(eb_robot *bot, uint32_t *size_kb, uint32_t *free_kb)
{
	const struct eb_message message = { .what = EB_MESSAGE_ABOUT };
	struct eb_answer answer;
	int r = bot != NULL ? ask(bot, &message, &answer) : EB_ERR_INVALID;

	if (r != EB_OK) {
		return r;
	}
	if (size_kb != NULL) {
		*size_kb = eb_answer_value(&answer, 3);
	}
	if (free_kb != NULL) {
		*free_kb = eb_answer_value(&answer, 4);
	}
	return eb_answer_value(&answer, 3) != 0 ? EB_OK : EB_ERR_NO_CARD;
}

int eb_list_clips(eb_robot *bot, struct eb_clip *clips, int room)
{
	int all, got = 0;

	if (bot == NULL || room < 0 || (clips == NULL && room > 0)) {
		return EB_ERR_INVALID;
	}
	do {
		const struct eb_message message = { .what = EB_MESSAGE_LIST, .offset = (uint32_t)got };
		struct eb_answer answer;
		int r = ask(bot, &message, &answer), here;
		size_t at = EB_ANSWER_HEAD;

		if (r != EB_OK) {
			return r;
		}
		all = (int)eb_answer_value(&answer, 1);
		here = (int)eb_answer_value(&answer, 2);
		if (here == 0) {
			return got;
		}
		for (int i = 0; i < here && got < room; i++, got++) {
			const uint8_t *entry = answer.bytes + at;
			struct eb_clip *clip = &clips[got];
			size_t len = at + 6 <= answer.len ? entry[5] : EB_CLIP_NAME;

			if (len >= EB_CLIP_NAME || at + 6 + len > answer.len) {
				return EB_ERR_IO;
			}
			clip->size = eb_get_le32(entry);
			clip->event = entry[4];
			memcpy(clip->name, entry + 6, len);
			clip->name[len] = '\0';
			at += 6 + len;
		}
	} while (got < room && got < all);
	return all;
}

float eb_send_progress(eb_robot *bot)
{
	float done = -1.0f;

	if (bot != NULL) {
		eb_mutex_lock(&bot->lock);
		if (bot->file_size > 0) {
			done = (float)((double)bot->file_sent / (double)bot->file_size);
		}
		eb_mutex_unlock(&bot->lock);
	}
	return done;
}

/* One file at a time. After this, end_file(). */
static void begin_file(eb_robot *bot, size_t size)
{
	eb_mutex_lock(&bot->lock);
	while (bot->file_size > 0) {
		eb_cond_wait(&bot->changed, &bot->lock);
	}
	bot->file_size = size;
	bot->file_sent = 0;
	eb_mutex_unlock(&bot->lock);
}

static void end_file(eb_robot *bot)
{
	eb_mutex_lock(&bot->lock);
	bot->file_size = 0;
	eb_cond_broadcast(&bot->changed);
	eb_mutex_unlock(&bot->lock);
}

/* All of it, in pieces. */
static int send_file(eb_robot *bot, int what, const char *name, const uint8_t *data, size_t size)
{
	int r = EB_OK;

	for (size_t at = 0; at < size && r == EB_OK; at += EB_MESSAGE_DATA) {
		const struct eb_message message = {
			.what = what,
			.offset = (uint32_t)at,
			.total = (uint32_t)size,
			.name = name,
			.data = data + at,
			.size = size - at < EB_MESSAGE_DATA ? size - at : EB_MESSAGE_DATA,
		};
		struct eb_answer answer;

		r = ask(bot, &message, &answer);
		eb_mutex_lock(&bot->lock);
		bot->file_sent = at + message.size;
		eb_mutex_unlock(&bot->lock);
	}
	return r;
}

int eb_send_clip(eb_robot *bot, const char *name, const uint8_t *data, size_t size)
{
	int r;

	if (bot == NULL || name == NULL || data == NULL || size > UINT32_MAX) {
		return EB_ERR_INVALID;
	}
	if (size < 12 || memcmp(data, "EBC1", 4) != 0) {
		snprintf(bot->error, sizeof(bot->error),
			 "%.60s is not a clip: ebclip.py makes them from pictures", name);
		return EB_ERR_INVALID;
	}
	begin_file(bot, size);
	r = send_file(bot, EB_MESSAGE_WRITE, name, data, size);
	end_file(bot);
	if (r == EB_ERR_INVALID) {
		snprintf(bot->error, sizeof(bot->error),
			 "%.60s: a clip's name has only letters, digits, spaces and _-.(), ends in "
			 ".ebc, and has up to %d characters", name, EB_MESSAGE_NAME - 1);
	}
	return r;
}

int eb_remove_clip(eb_robot *bot, const char *name)
{
	const struct eb_message message = { .what = EB_MESSAGE_REMOVE, .name = name };
	struct eb_answer answer;

	return bot != NULL && name != NULL ? ask(bot, &message, &answer) : EB_ERR_INVALID;
}

/* Which firmware runs in a robot that has restarted? EB_OK: this build, and it stays.
 * EB_ERR_FIRMWARE: another. Anything else: it does not say yet. */
static int which_firmware(eb_robot *bot, uint32_t build)
{
	const struct eb_message message = { .what = EB_MESSAGE_ABOUT };
	struct eb_answer answer;

	/* A new one is on trial until somebody has read an answer from it. The next one says
	 * whether that was enough. */
	for (int i = 0; i < 3; i++) {
		int r = ask_now(bot, &message, &answer);
		uint32_t state;

		if (r != EB_OK) {
			return r;
		}
		state = eb_answer_value(&answer, 6);
		if (state == EB_UPDATE_READY) {
			return EB_ERR_TIMEOUT;
		}
		if (eb_answer_value(&answer, 5) != build) {
			return EB_ERR_FIRMWARE;
		}
		if (state == EB_UPDATE_NONE) {
			return EB_OK;
		}
	}
	return EB_ERR_FIRMWARE;
}

/* Restart the robot, and wait until it is back and says what it runs. */
static int restart(eb_robot *bot, uint32_t build)
{
	const struct eb_message message = { .what = EB_MESSAGE_RESTART };
	struct eb_answer answer;
	uint64_t start;
	int r = take_turn(bot);

	if (r != EB_OK) {
		return r;
	}
	r = ask_now(bot, &message, &answer);
	start = eb_clock_ms();
	while (r == EB_OK) {
		int closing;

		eb_mutex_lock(&bot->lock);
		if (!bot->closing) {
			eb_cond_wait_ms(&bot->changed, &bot->lock, bot->timing.restart_look_ms);
		}
		closing = bot->closing;
		eb_mutex_unlock(&bot->lock);
		if (closing) {
			r = EB_ERR_NOT_CONNECTED;       /* the robot goes on without us */
		} else if (bot->t.reopen(bot->t.ctx, &bot->t.release) == EB_OK) {
			int back = which_firmware(bot, build);

			if (back == EB_OK || back == EB_ERR_FIRMWARE) {
				end_turn(bot, 1);
				return back;
			}
		}
		if (r == EB_OK && eb_clock_ms() - start >= bot->timing.restart_limit_ms) {
			r = EB_ERR_TIMEOUT;
		}
	}
	end_turn(bot, 0);
	return r;
}

int eb_update(eb_robot *bot, const uint8_t *data, size_t size)
{
	const struct eb_message about = { .what = EB_MESSAGE_ABOUT };
	const char *why = NULL;
	struct eb_firmware file;
	struct eb_answer answer;
	int r;

	if (bot == NULL || data == NULL) {
		return EB_ERR_INVALID;
	}
	if (eb_firmware_read(data, size, &file) != EB_OK) {
		snprintf(bot->error, sizeof(bot->error),
			 "that is not a firmware for the robot: its build makes one, zephyr.signed.bin");
		return EB_ERR_INVALID;
	}
	r = ask(bot, &about, &answer);
	if (r == EB_OK && eb_answer_value(&answer, 5) == file.build &&
	    eb_answer_value(&answer, 6) != EB_UPDATE_READY) {
		return EB_OK;   /* it has it */
	}
	if (r == EB_OK && ((eb_answer_value(&answer, 2) & EB_CAN_UPDATE) == 0 || bot->t.reopen == NULL)) {
		r = EB_ERR_NOT_SUPPORTED;
	}
	if (r == EB_ERR_NOT_SUPPORTED) {
		snprintf(bot->error, sizeof(bot->error),
			 "the robot has no bootloader: put one in it once with a programmer, "
			 "together with this project's firmware, 3.2 or later");
	}
	if (r != EB_OK) {
		return r;
	}

	begin_file(bot, size);
	r = send_file(bot, EB_MESSAGE_UPDATE, NULL, data, size);
	if (r == EB_ERR_INVALID) {
		why = "the robot does not take it: it is damaged, too large, or for another board";
	} else if (r == EB_ERR_CARD) {
		why = "its flash failed";
		r = EB_ERR_FIRMWARE;
	} else if (r == EB_OK) {
		r = restart(bot, file.build);
		if (r == EB_ERR_FIRMWARE) {
			why = "the new one did not work";
		} else if (r == EB_ERR_TIMEOUT) {
			why = "it did not come back after the restart: unplug it and plug it in again";
		}
	}
	end_file(bot);
	if (why != NULL) {
		snprintf(bot->error, sizeof(bot->error), "%s", why);
	}
	return r;
}

int eb_set_extra(eb_robot *bot, const uint8_t *data, size_t len)
{
	if (bot == NULL || (data == NULL && len > 0) || len > EB_EXTRA_BYTES) {
		return EB_ERR_INVALID;
	}
	eb_mutex_lock(&bot->lock);
	if (len > 0) {
		memcpy(bot->extra, data, len);
	}
	eb_mutex_unlock(&bot->lock);
	return EB_OK;
}

int eb_sync(eb_robot *bot)
{
	int before;

	if (bot == NULL) {
		return EB_ERR_INVALID;
	}
	eb_mutex_lock(&bot->lock);
	bot->syncs++;
	while (!bot->closing &&
	       (bot->busy || bot->asking || (bot->askers > 0 && !bot->asked_last))) {
		eb_cond_wait(&bot->changed, &bot->lock);
	}
	bot->syncs--;
	before = bot->result;
	bot->result = EB_OK;
	bot->asked_last = 0;
	if (!bot->open || !bot->connected || bot->closing) {
		eb_cond_broadcast(&bot->changed);
		eb_mutex_unlock(&bot->lock);
		return before != EB_OK ? before : EB_ERR_NOT_CONNECTED;
	}
	memcpy(bot->tx_image, bot->image, sizeof(bot->image));
	memcpy(bot->tx_extra, bot->extra, sizeof(bot->extra));
	bot->busy = 1;
	eb_cond_broadcast(&bot->changed);
	eb_mutex_unlock(&bot->lock);
	return before;
}

int eb_wait(eb_robot *bot)
{
	int r;

	if (bot == NULL) {
		return EB_ERR_INVALID;
	}
	eb_mutex_lock(&bot->lock);
	r = bot->open ? wait_locked(bot) : EB_ERR_NOT_CONNECTED;
	eb_mutex_unlock(&bot->lock);
	return r;
}

int eb_get_joints(eb_robot *bot, float angles[EB_JOINT_COUNT])
{
	if (bot == NULL || angles == NULL) {
		return EB_ERR_INVALID;
	}
	eb_mutex_lock(&bot->lock);
	eb_extra_unpack(bot->status, angles);
	eb_mutex_unlock(&bot->lock);
	return EB_OK;
}

int eb_get_extra(eb_robot *bot, uint8_t out[EB_EXTRA_BYTES])
{
	if (bot == NULL || out == NULL) {
		return EB_ERR_INVALID;
	}
	eb_mutex_lock(&bot->lock);
	memcpy(out, bot->status, sizeof(bot->status));
	eb_mutex_unlock(&bot->lock);
	return EB_OK;
}

uint32_t eb_frames(const eb_robot *bot)
{
	return bot != NULL ? bot->frames : 0;
}

static int is_loopback(const eb_robot *bot)
{
	return bot->open && bot->t.name != NULL && strcmp(bot->t.name, "loopback") == 0;
}

int eb_loopback_received(eb_robot *bot, uint8_t *rgb, uint8_t extra[EB_EXTRA_BYTES])
{
	int r;

	if (bot == NULL) {
		return EB_ERR_INVALID;
	}
	eb_mutex_lock(&bot->lock);
	r = is_loopback(bot) ? eb_loopback_peek(bot->t.ctx, rgb, extra, NULL) : EB_ERR_INVALID;
	eb_mutex_unlock(&bot->lock);
	return r;
}

int eb_loopback_notice(eb_robot *bot, int event)
{
	int r = EB_ERR_INVALID;

	if (bot == NULL || event <= EB_EVENT_NONE || event > EB_EVENT_SHAKEN) {
		return EB_ERR_INVALID;
	}
	eb_mutex_lock(&bot->lock);
	if (is_loopback(bot)) {
		eb_loopback_sense(bot->t.ctx, event);
		r = EB_OK;
	}
	eb_mutex_unlock(&bot->lock);
	return r;
}

struct eb_transport *eb_robot_transport(eb_robot *bot)
{
	return &bot->t;
}

int eb_robot_waiting(eb_robot *bot)
{
	int n;

	eb_mutex_lock(&bot->lock);
	n = bot->syncs;
	eb_mutex_unlock(&bot->lock);
	return n;
}

uint8_t *eb_compat_rx_block(eb_robot *bot)
{
	eb_mutex_lock(&bot->lock);
	memcpy(bot->compat_rx, bot->status, sizeof(bot->status));
	eb_mutex_unlock(&bot->lock);
	return bot->compat_rx;
}
