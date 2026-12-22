/*
 * "loopback": a robot emulated inside the process, for tests and demos with
 * no hardware. It answers the protocol as the firmware does (2.Firmware/
 * electronbot-zephyr/src/stream.c): a status block before each chunk, then
 * 43008 and 224 bytes; after a whole frame its joints go to the set-points
 * if the motors are on. A write out of turn is an error, and the robot
 * starts again at chunk 0, as the firmware drops a malformed transfer and
 * starts over when the host goes quiet.
 *
 * It also answers messages, has a 256 MB card in its head, empty at first, and
 * takes a new firmware, whose version it says from then on (src/messages.c,
 * src/card.c and src/update.c there).
 */
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "eb_internal.h"
#include "eb_thread.h"

enum expect { EXPECT_STATUS, EXPECT_BODY, EXPECT_TAIL, EXPECT_MESSAGE };

#define CARD_KB (256u * 1024u)

/* The firmware that it has at first; and the most that one may have. */
#define VERSION 0x030200u
#define BUILD   0x10093B07u
#define FIRMWARE_BYTES (256u * 1024u)

/* What each look for it finds, after it was told to restart: the robot, which has not left yet;
 * the robot again, but it leaves as soon as it is asked something; none; and the robot, back. */
#define AWAY    4
#define LEAVING 3
#define LEFT    2
#define BACK    0

struct clip {
	struct clip *next;
	char name[EB_MESSAGE_NAME];
	uint32_t size;
	uint8_t *data;
};

struct loopback {
	eb_mutex lock;
	enum expect expect;
	int chunk;
	int enabled;
	float measured[EB_JOINT_COUNT];
	uint8_t event, count;            /* the last thing it noticed, and how many */
	int held;
	uint32_t frames;
	uint8_t extra[EB_EXTRA_BYTES];   /* the last extra block */
	uint8_t rx[EB_FRAME_BYTES];      /* the frame being received */
	uint8_t frame[EB_FRAME_BYTES];   /* the last whole frame */
	uint8_t message[EB_MESSAGE_HEAD + EB_MESSAGE_DATA + 512];
	size_t message_len;
	uint8_t answer[EB_ANSWER_MOST];
	size_t answer_len;               /* 0: there is none to read */
	uint32_t card_kb;                           /* 0: there is none */
	struct clip *clips;
	struct clip *arriving;           /* the one that is on its way */
	uint32_t arrived;
	enum eb_loopback_update updates;
	struct eb_firmware runs, next;
	int state;                       /* enum eb_update_state */
	int leaves;                      /* it restarts once its answer is read */
	int away;                        /* so many looks more until it is back */
	uint32_t firmware_size, firmware_arrived;
	uint8_t firmware[FIRMWARE_BYTES];   /* the one that is on its way */
};

static void restart(struct loopback *lb)
{
	lb->expect = EXPECT_STATUS;
	lb->chunk = 0;
}

/* The bcdDevice of a firmware: 3.2.0 has 0x0320. */
static unsigned int usb_release(uint32_t version)
{
	return (version >> 16 & 0xff) << 8 | (version >> 8 & 0x0f) << 4 | (version & 0x0f);
}

/* ------------------------------------------------------------------ messages */

static int same_name(const char *a, const char *b)
{
	while (*a != '\0' && tolower((unsigned char)*a) == tolower((unsigned char)*b)) {
		a++;
		b++;
	}
	return tolower((unsigned char)*a) == tolower((unsigned char)*b);
}

/* What a clip of this name answers to, or -1 if there cannot be one. */
static int event_of(const char *name)
{
	size_t len = strlen(name);

	if (len < 5 || !same_name(name + len - 4, ".ebc") || name[0] == '.' || name[0] == ' ' ||
	    strspn(name, "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 _-.()") != len) {
		return -1;
	}
	for (int e = EB_EVENT_UP; e <= EB_EVENT_SHAKEN; e++) {
		const char *event = eb_event_name(e);
		size_t n = strlen(event), same = 0;

		while (same < n && tolower((unsigned char)name[same]) == event[same]) {
			same++;
		}
		if (same == n && !isalpha((unsigned char)name[n]) && name[n] != '_') {
			return e;
		}
	}
	return EB_EVENT_NONE;
}

static uint32_t kb(uint32_t bytes)
{
	return (bytes + 1023) / 1024;
}

static uint32_t free_kb(const struct loopback *lb)
{
	uint32_t used = 0;

	for (const struct clip *c = lb->clips; c != NULL; c = c->next) {
		used += kb(c->size);
	}
	return used < lb->card_kb ? lb->card_kb - used : 0;
}

static void free_clip(struct clip *clip)
{
	if (clip != NULL) {
		free(clip->data);
		free(clip);
	}
}

static int remove_clip(struct loopback *lb, const char *name)
{
	for (struct clip **at = &lb->clips; *at != NULL; at = &(*at)->next) {
		if (same_name((*at)->name, name)) {
			struct clip *gone = *at;

			*at = gone->next;
			free_clip(gone);
			return EB_ANSWER_OK;
		}
	}
	return EB_ANSWER_NOT_FOUND;
}

static int write_clip(struct loopback *lb, const struct eb_message *m)
{
	struct clip *clip = lb->arriving;
	struct clip **end = &lb->clips;

	if (event_of(m->name) < 0 || m->size == 0 || m->offset > m->total ||
	    m->size > m->total - m->offset) {
		return EB_ANSWER_WRONG;
	}
	if (m->offset == 0) {
		free_clip(clip);
		lb->arriving = NULL;
		if (m->total / 1024 >= free_kb(lb)) {
			return EB_ANSWER_FULL;
		}
		clip = calloc(1, sizeof(*clip));
		if (clip == NULL || (clip->data = malloc(m->total)) == NULL) {
			free(clip);
			return EB_ANSWER_FAILED;
		}
		memcpy(clip->name, m->name, strlen(m->name));
		clip->size = m->total;
		lb->arriving = clip;
		lb->arrived = 0;
	} else if (clip == NULL || m->offset != lb->arrived || m->total != clip->size ||
		   strcmp(m->name, clip->name) != 0) {
		return EB_ANSWER_WRONG;
	}
	memcpy(clip->data + m->offset, m->data, m->size);
	lb->arrived += (uint32_t)m->size;
	if (lb->arrived == clip->size) {
		(void)remove_clip(lb, clip->name);
		while (*end != NULL) {
			end = &(*end)->next;
		}
		*end = clip;
		lb->arriving = NULL;
	}
	return EB_ANSWER_OK;
}

static int list_clips(struct loopback *lb, uint32_t first)
{
	uint32_t all = 0, here = 0;

	lb->answer_len = EB_ANSWER_HEAD;
	for (const struct clip *c = lb->clips; c != NULL; c = c->next, all++) {
		size_t len = strlen(c->name);
		uint8_t *entry = lb->answer + lb->answer_len;

		if (all >= first && all - first == here &&
		    lb->answer_len + 6 + len <= sizeof(lb->answer) - 4) {
			eb_put_le32(entry, c->size);
			entry[4] = (uint8_t)event_of(c->name);
			entry[5] = (uint8_t)len;
			memcpy(entry + 6, c->name, len);
			lb->answer_len += 6 + len;
			here++;
		}
	}
	eb_put_le32(lb->answer + 8, all);
	eb_put_le32(lb->answer + 12, here);
	return EB_ANSWER_OK;
}

static int write_firmware(struct loopback *lb, const struct eb_message *m)
{
	if (lb->updates == EB_LOOPBACK_CANNOT) {
		return EB_ANSWER_UNKNOWN;
	}
	if (lb->updates == EB_LOOPBACK_FAILS || lb->state == EB_UPDATE_TRIAL) {
		return EB_ANSWER_FAILED;
	}
	if (m->offset == 0) {
		lb->state = EB_UPDATE_NONE;
		lb->firmware_size = m->total;
		lb->firmware_arrived = 0;
	}
	if (m->size == 0 || m->total != lb->firmware_size || m->total > FIRMWARE_BYTES ||
	    m->offset != lb->firmware_arrived || m->size > m->total - m->offset ||
	    (m->size % 4 != 0 && m->offset + m->size != m->total)) {
		return EB_ANSWER_WRONG;
	}
	memcpy(lb->firmware + m->offset, m->data, m->size);
	lb->firmware_arrived += (uint32_t)m->size;
	if (lb->firmware_arrived == m->total) {
		if (lb->updates == EB_LOOPBACK_REFUSES ||
		    eb_firmware_read(lb->firmware, m->total, &lb->next) != EB_OK) {
			return EB_ANSWER_WRONG;
		}
		lb->state = EB_UPDATE_READY;
	}
	return EB_ANSWER_OK;
}

static void about(struct loopback *lb)
{
	eb_put_le32(lb->answer + 8, lb->runs.version);
	eb_put_le32(lb->answer + 12, 1 | (lb->updates != EB_LOOPBACK_CANNOT ? EB_CAN_UPDATE : 0));
	eb_put_le32(lb->answer + 16, lb->card_kb);
	eb_put_le32(lb->answer + 20, free_kb(lb));
	eb_put_le32(lb->answer + 24, lb->runs.build);
	eb_put_le32(lb->answer + 28, (uint32_t)lb->state);
}

/* Its answer has been read. */
static void answered(struct loopback *lb)
{
	lb->answer_len = 0;
	if (lb->state == EB_UPDATE_TRIAL && lb->updates != EB_LOOPBACK_DOES_NOT_KEEP) {
		lb->state = EB_UPDATE_NONE;
	}
	if (lb->leaves) {
		lb->leaves = 0;
		lb->away = AWAY;
	}
}

/* The message is whole: do what it says. */
static void attend(struct loopback *lb)
{
	const uint8_t *head = lb->message;
	const struct eb_message m = {
		.what = head[4],
		.offset = eb_get_le32(head + 8),
		.total = eb_get_le32(head + 12),
		.name = (const char *)head + 24,
		.data = head + EB_MESSAGE_HEAD,
		.size = eb_get_le32(head + 16),
	};
	int result = EB_ANSWER_UNKNOWN;

	memset(lb->answer, 0, sizeof(lb->answer));
	lb->answer_len = 0;
	lb->leaves = 0;
	if (memchr(m.name, '\0', EB_MESSAGE_NAME) == NULL ||
	    m.size > lb->message_len - EB_MESSAGE_HEAD) {
		result = EB_ANSWER_WRONG;
	} else if (m.what == EB_MESSAGE_ABOUT) {
		about(lb);
		result = EB_ANSWER_OK;
	} else if (m.what >= EB_MESSAGE_LIST && m.what <= EB_MESSAGE_WRITE && lb->card_kb == 0) {
		result = EB_ANSWER_NO_CARD;
	} else if (m.what == EB_MESSAGE_LIST) {
		result = list_clips(lb, m.offset);
	} else if (m.what == EB_MESSAGE_REMOVE) {
		result = event_of(m.name) < 0 ? EB_ANSWER_WRONG : remove_clip(lb, m.name);
	} else if (m.what == EB_MESSAGE_WRITE) {
		result = write_clip(lb, &m);
	} else if (m.what == EB_MESSAGE_UPDATE) {
		result = write_firmware(lb, &m);
	} else if (m.what == EB_MESSAGE_RESTART && lb->updates != EB_LOOPBACK_CANNOT) {
		lb->leaves = 1;
		result = EB_ANSWER_OK;
	}
	memcpy(lb->answer, "EBA1", 4);
	lb->answer[4] = head[4];
	lb->answer[5] = (uint8_t)result;
	memcpy(lb->answer + 6, head + 6, 2);
	if (lb->answer_len < EB_ANSWER_LEAST) {
		lb->answer_len = EB_ANSWER_LEAST;
	}
	if (lb->answer_len % 64 == 0) {
		lb->answer_len += 4;
	}
}

/* A piece of a message. A short packet ends it. */
static int gather(struct loopback *lb, const uint8_t *data, size_t len)
{
	if (lb->message_len + len > sizeof(lb->message)) {
		return EB_ERR_IO;
	}
	memcpy(lb->message + lb->message_len, data, len);
	lb->message_len += len;
	if (len % 512 == 0) {
		lb->expect = EXPECT_MESSAGE;
		return EB_OK;
	}
	lb->expect = EXPECT_STATUS;
	lb->chunk = 0;
	if (lb->message_len < EB_MESSAGE_HEAD) {
		return EB_ERR_IO;
	}
	attend(lb);
	return EB_OK;
}

static int lb_read(void *ctx, uint8_t *buf, size_t size, size_t *got, unsigned int timeout_ms)
{
	struct loopback *lb = ctx;
	uint8_t status[EB_STATUS_BYTES] = { 0 };

	(void)timeout_ms;
	*got = 0;
	if (size < sizeof(status)) {
		return EB_ERR_IO;
	}
	eb_mutex_lock(&lb->lock);
	if (lb->away != BACK && lb->away != LEAVING) {
		eb_mutex_unlock(&lb->lock);
		return EB_ERR_DISCONNECTED;
	}
	if (lb->answer_len > 0 && size >= lb->answer_len) {
		memcpy(buf, lb->answer, lb->answer_len);
		*got = lb->answer_len;
		answered(lb);
		eb_mutex_unlock(&lb->lock);
		return EB_OK;
	}
	eb_extra_pack(status, lb->measured, 0);
	status[EB_EXTRA_MARK_AT] = EB_EXTRA_MARK;   /* all the joints are fine */
	status[EB_STATUS_FLAGS_AT] = lb->held ? EB_STATUS_HELD : 0;
	status[EB_STATUS_EVENT_AT] = (uint8_t)(lb->event | lb->count << 4);
	status[EB_STATUS_ACCEL_AT + 2] = 64;        /* it stands still: 1 g up */
	/* Read twice with no chunk between: the firmware offers a fresh status
	 * once the host has been quiet a while; this robot does at once. */
	lb->expect = EXPECT_BODY;
	eb_mutex_unlock(&lb->lock);

	memcpy(buf, status, sizeof(status));
	*got = sizeof(status);
	return EB_OK;
}

static void frame_done(struct loopback *lb)
{
	float setpoints[EB_JOINT_COUNT];

	memcpy(lb->frame, lb->rx, sizeof(lb->frame));
	lb->frames++;
	lb->enabled = lb->extra[0] != 0;
	if (lb->enabled) {
		eb_extra_unpack(lb->extra, setpoints);
		memcpy(lb->measured, setpoints, sizeof(setpoints));
	}
}

static int lb_write(void *ctx, const uint8_t *data, size_t len, unsigned int timeout_ms)
{
	struct loopback *lb = ctx;
	uint8_t *stripe;
	int r = EB_OK;

	(void)timeout_ms;
	eb_mutex_lock(&lb->lock);
	stripe = lb->rx + (size_t)lb->chunk * EB_CHUNK_IMAGE_BYTES;
	if (lb->away != BACK && lb->away != LEAVING) {
		r = EB_ERR_DISCONNECTED;
	} else if (lb->expect == EXPECT_MESSAGE) {
		r = gather(lb, data, len);
	} else if (lb->expect == EXPECT_BODY && len >= 4 && len <= 512 && memcmp(data, "EBM1", 4) == 0) {
		lb->message_len = 0;
		r = gather(lb, data, len);
	} else if (lb->expect == EXPECT_BODY && len == EB_CHUNK_BODY_BYTES) {
		memcpy(stripe, data, len);
		lb->expect = EXPECT_TAIL;
	} else if (lb->expect == EXPECT_TAIL && len == EB_TAIL_BYTES) {
		memcpy(stripe + EB_CHUNK_BODY_BYTES, data, EB_TAIL_IMAGE_BYTES);
		memcpy(lb->extra, data + EB_TAIL_IMAGE_BYTES, EB_EXTRA_BYTES);
		lb->expect = EXPECT_STATUS;
		if (++lb->chunk == EB_CHUNKS) {
			lb->chunk = 0;
			frame_done(lb);
		}
	} else {
		restart(lb);
		r = EB_ERR_IO;
	}
	eb_mutex_unlock(&lb->lock);
	return r;
}

/* It comes back with the new firmware, if there is one. */
static int lb_reopen(void *ctx, unsigned int *release)
{
	struct loopback *lb = ctx;
	int found;

	eb_mutex_lock(&lb->lock);
	if (lb->away > (lb->updates == EB_LOOPBACK_STAYS_AWAY ? BACK + 1 : BACK) && --lb->away == BACK) {
		restart(lb);
		if (lb->state == EB_UPDATE_READY && lb->updates != EB_LOOPBACK_GOES_BACK) {
			lb->runs = lb->next;
			lb->state = EB_UPDATE_TRIAL;
		} else {
			lb->state = EB_UPDATE_NONE;
		}
	}
	found = lb->away == BACK || lb->away >= LEFT;
	*release = usb_release(lb->runs.version);
	eb_mutex_unlock(&lb->lock);
	return found ? EB_OK : EB_ERR_NOT_FOUND;
}

static void lb_close(void *ctx)
{
	struct loopback *lb = ctx;

	free_clip(lb->arriving);
	while (lb->clips != NULL) {
		struct clip *next = lb->clips->next;

		free_clip(lb->clips);
		lb->clips = next;
	}
	eb_mutex_destroy(&lb->lock);
	free(lb);
}

int eb_loopback_open(struct eb_transport *t, char *err, size_t errlen)
{
	struct loopback *lb = calloc(1, sizeof(*lb));

	if (lb == NULL) {
		snprintf(err, errlen, "out of memory for the emulated robot");
		return EB_ERR_NO_MEMORY;
	}
	eb_mutex_init(&lb->lock);
	restart(lb);

	t->name = "loopback";
	t->read = lb_read;
	t->write = lb_write;
	t->close = lb_close;
	t->reopen = lb_reopen;
	t->ctx = lb;
	lb->runs = (struct eb_firmware){ VERSION, BUILD };
	t->release = usb_release(lb->runs.version);
	lb->card_kb = CARD_KB;
	return EB_OK;
}

void eb_loopback_updates(void *ctx, enum eb_loopback_update how)
{
	struct loopback *lb = ctx;

	eb_mutex_lock(&lb->lock);
	lb->updates = how;
	eb_mutex_unlock(&lb->lock);
}

void eb_loopback_card(void *ctx, uint32_t kb)
{
	struct loopback *lb = ctx;

	eb_mutex_lock(&lb->lock);
	lb->card_kb = kb;
	eb_mutex_unlock(&lb->lock);
}

void eb_loopback_sense(void *ctx, int event)
{
	struct loopback *lb = ctx;

	eb_mutex_lock(&lb->lock);
	lb->event = (uint8_t)event;
	lb->count = (lb->count + 1) & 0x0F;
	if (event == EB_EVENT_PICKED_UP || event == EB_EVENT_SHAKEN) {
		lb->held = 1;
	} else if (event == EB_EVENT_PUT_DOWN) {
		lb->held = 0;
	}
	eb_mutex_unlock(&lb->lock);
}

int eb_loopback_peek(void *ctx, uint8_t *rgb, uint8_t extra[EB_EXTRA_BYTES], uint32_t *frames)
{
	struct loopback *lb = ctx;

	eb_mutex_lock(&lb->lock);
	if (rgb != NULL) {
		memcpy(rgb, lb->frame, sizeof(lb->frame));
	}
	if (extra != NULL) {
		memcpy(extra, lb->extra, sizeof(lb->extra));
	}
	if (frames != NULL) {
		*frames = lb->frames;
	}
	eb_mutex_unlock(&lb->lock);
	return EB_OK;
}
