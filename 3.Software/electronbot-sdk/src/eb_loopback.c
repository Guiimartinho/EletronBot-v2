/*
 * "loopback": a robot emulated inside the process, for tests and demos with
 * no hardware. It answers the protocol as the firmware does (2.Firmware/
 * electronbot-zephyr/src/stream.c): a status block before each chunk, then
 * 43008 and 224 bytes; after a whole frame its joints go to the set-points
 * if the motors are on. A write out of turn is an error, and the robot
 * starts again at chunk 0, as the firmware drops a malformed transfer and
 * starts over when the host goes quiet.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "eb_internal.h"
#include "eb_thread.h"

enum expect { EXPECT_STATUS, EXPECT_BODY, EXPECT_TAIL };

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
};

static void restart(struct loopback *lb)
{
	lb->expect = EXPECT_STATUS;
	lb->chunk = 0;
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
	if (lb->expect == EXPECT_BODY && len == EB_CHUNK_BODY_BYTES) {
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

static void lb_close(void *ctx)
{
	struct loopback *lb = ctx;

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
	t->ctx = lb;
	return EB_OK;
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
