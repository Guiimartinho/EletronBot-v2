/*
 * Frame stream engine.
 *
 * Same order of operations as the original loop: status, chunk, extra data
 * (enable change, set-points), wait for the previous LCD transfer, start
 * the LCD transfer of this chunk; after 4 chunks, update the joints. The two
 * receive buffers alternate as the original's ping-pong buffers: the next
 * chunk is received into one while the LCD is fed from the other, and the
 * host only sends it after reading the next status, so the stream paces
 * itself.
 *
 * Added over the original: if the host goes quiet in the middle of a frame
 * (its program stopped), the device starts again at chunk 0 and offers a
 * fresh status, so the next program to connect starts in step instead of
 * finding the device stuck mid-frame. Between events the joints move on by
 * themselves (eb_robot_tick), and while no program has the robot, it shows
 * its own face, drawn in the buffer that no transfer is using (solo.h). A
 * transfer that is not a chunk may be a message, which gets an answer
 * (messages.h).
 */
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>

#include "display.h"
#include "messages.h"
#include "protocol.h"
#include "sensors.h"
#include "solo.h"
#include "stream.h"
#include "update.h"
#include "usb_link.h"
#include "watchdog.h"

LOG_MODULE_REGISTER(eb_stream, CONFIG_EB_LOG_LEVEL);

enum buf_state {
	BUF_FREE,
	BUF_ARMED, /* queued for the next chunk */
	BUF_HELD,  /* received, being processed */
	BUF_ASKED, /* with a message that has no answer yet */
	BUF_LCD,   /* being sent to the LCD */
	BUF_SOLO,  /* the robot's own face is drawn in it */
};

struct stream {
	struct eb_robot *robot;
	enum buf_state buf[EB_LINK_BUFFERS];
	int chunk;            /* index of the next chunk, 0..3 */
	bool configured;
	bool status_pending;  /* a status packet is queued and not read yet */
	bool asked;           /* the host waits for an answer */
	bool answer_pending;  /* which is queued, after the status if there is one */
	bool leaving;         /* to a restart: it listens to no program any more */
};

static struct stream s;
static struct eb_stream_stats stats;

void eb_stream_get_stats(struct eb_stream_stats *out)
{
	*out = stats;
}

const struct eb_robot *eb_stream_robot(void)
{
	return s.robot;
}

static void arm_free_buffer(void)
{
	for (int i = 0; i < EB_LINK_BUFFERS; i++) {
		/* One message at a time. If the link was reset since, the next program's first
		 * transfer waits until the robot is done with this one. */
		if (s.buf[i] == BUF_ARMED || s.buf[i] == BUF_ASKED) {
			return;
		}
	}
	for (int i = 0; i < EB_LINK_BUFFERS; i++) {
		if (s.buf[i] == BUF_FREE) {
			int ret = eb_link_arm(i);

			if (ret == 0) {
				s.buf[i] = BUF_ARMED;
			} else {
				LOG_ERR("cannot queue receive buffer (%d)", ret);
			}
			return;
		}
	}
}

static void send_status(void)
{
	uint8_t status[EB_STATUS_BYTES];
	int ret;

	if (!s.configured || s.status_pending || s.asked || s.answer_pending) {
		return;
	}
	eb_robot_status(s.robot, status);
	eb_sensors_status(status);
	ret = eb_link_send(status, sizeof(status));
	if (ret == 0) {
		s.status_pending = true;
	} else {
		LOG_ERR("cannot queue status (%d)", ret);
	}
}

static void finish_lcd_transfer(void)
{
	if (eb_display_wait(K_MSEC(CONFIG_EB_LCD_TIMEOUT_MS)) != 0) {
		stats.lcd_timeouts++;
		LOG_ERR("LCD transfer timed out");
	}
	for (int i = 0; i < EB_LINK_BUFFERS; i++) {
		if (s.buf[i] == BUF_LCD) {
			s.buf[i] = BUF_FREE;
		}
	}
}

/* The robot's own face, while there is no program to send another. */
static uint32_t solo_tick(void)
{
	if (!IS_ENABLED(CONFIG_EB_LIFE) || !s.robot->alone || s.chunk != 0) {
		return INT32_MAX;
	}
	for (int i = 0; i < EB_LINK_BUFFERS; i++) {
		if (s.buf[i] == BUF_SOLO) {
			return eb_solo_step();
		}
	}
	finish_lcd_transfer();
	for (int i = 0; i < EB_LINK_BUFFERS; i++) {
		if (s.buf[i] == BUF_FREE) {
			s.buf[i] = BUF_SOLO;
			eb_solo_start(eb_link_buffer(i));
			return eb_solo_step();
		}
	}
	return CONFIG_EB_RESYNC_TIMEOUT_MS;
}

static void end_solo(void)
{
	for (int i = 0; i < EB_LINK_BUFFERS; i++) {
		if (s.buf[i] == BUF_SOLO) {
			eb_solo_stop();
			s.buf[i] = BUF_FREE;
		}
	}
}

/* The next chunk is a frame's first one, whatever came before. */
static void start_over(void)
{
	if (s.chunk != 0) {
		LOG_WRN("host stopped at chunk %d, starting again at chunk 0", s.chunk);
		stats.resyncs++;
		s.chunk = 0;
	}
}

static void on_chunk(const struct eb_link_event *ev)
{
	uint8_t *data = eb_link_buffer(ev->buf);

	if (ev->err == 0 && ev->len != EB_RX_BUF_BYTES && eb_messages_take(data, ev->len)) {
		s.buf[ev->buf] = BUF_ASKED;
		s.asked = true;
		start_over();
		return;
	}
	if (ev->err != 0 || ev->len != EB_RX_BUF_BYTES) {
		/* Cancelled (link reset) or not a chunk: drop it. */
		s.buf[ev->buf] = BUF_FREE;
		if (ev->err == 0) {
			stats.bad_chunks++;
			LOG_WRN("dropped a %u-byte transfer", ev->len);
		}
		if (s.configured) {
			arm_free_buffer();
		}
		return;
	}

	s.buf[ev->buf] = BUF_HELD;
	stats.chunks++;

	eb_robot_apply_extra(s.robot, data + EB_CHUNK_IMAGE_BYTES);

	end_solo();
	finish_lcd_transfer();
	arm_free_buffer();
	if (eb_display_write(data, EB_CHUNK_IMAGE_BYTES, s.chunk != 0) == 0) {
		s.buf[ev->buf] = BUF_LCD;
	} else {
		s.buf[ev->buf] = BUF_FREE;
		arm_free_buffer();
	}

	if (++s.chunk == EB_CHUNKS) {
		s.chunk = 0;
		stats.frames++;
		k_msleep(1);
		eb_robot_update_joints(s.robot);
		k_msleep(1);
	}
	send_status();
}

static void on_answer(void)
{
	size_t len;
	const uint8_t *answer = eb_messages_answer(&len);

	for (int i = 0; i < EB_LINK_BUFFERS; i++) {
		if (s.buf[i] == BUF_ASKED) {
			s.buf[i] = BUF_FREE;
		}
	}
	if (s.configured) {
		arm_free_buffer();
	}
	if (!s.asked) {
		return;                 /* who asked is gone */
	}
	eb_robot_host_waits(s.robot);
	s.asked = false;
	s.answer_pending = eb_link_send(answer, len) == 0;
	if (!s.answer_pending) {
		LOG_ERR("cannot queue an answer");
		send_status();
	}
}

/* The host has read an answer. */
static void on_answered(void)
{
	if (!eb_messages_answered()) {
		send_status();
		return;
	}
	/* To a restart. The servos would hold their joints meanwhile: first they let go. */
	eb_link_leave();
	s.configured = false;
	eb_robot_host_gone(s.robot);
	s.leaving = true;
}

static void on_event(const struct eb_link_event *ev)
{
	switch (ev->type) {
	case EB_LINK_CONFIGURED:
		s.configured = true;
		s.status_pending = s.asked = s.answer_pending = false;
		s.chunk = 0;
		arm_free_buffer();
		send_status();
		break;
	case EB_LINK_UNCONFIGURED:
		s.configured = false;
		s.status_pending = s.asked = s.answer_pending = false;
		s.chunk = 0;
		eb_robot_host_gone(s.robot);
		break;
	case EB_LINK_SENT:
		if (s.status_pending) {
			s.status_pending = false;
		} else if (s.answer_pending) {
			s.answer_pending = false;
			if (ev->err == 0) {
				on_answered();
			}
		}
		break;
	case EB_LINK_CHUNK:
		on_chunk(ev);
		break;
	case EB_LINK_ANSWER:
		on_answer();
		break;
	default:
		break;
	}
}

static void on_quiet(void)
{
	if (!s.configured) {
		return;
	}
	start_over();
	/* If the host read the status but sent nothing, offer a new one. */
	send_status();
}

void eb_stream_run(struct eb_robot *robot)
{
	struct eb_link_event ev;
	int64_t last = k_uptime_get();      /* the last event, or on_quiet() */

	s.robot = robot;

	for (;;) {
		int64_t quiet = last + CONFIG_EB_RESYNC_TIMEOUT_MS - k_uptime_get();
		uint32_t wait;

		if (s.asked) {
			/* A card may take its time to write: the host is not to blame. */
			eb_robot_host_waits(robot);
		}
		if (s.leaving && (!robot->enabled || !IS_ENABLED(CONFIG_EB_SAFETY))) {
			eb_update_restart();
		}
		wait = MIN(eb_robot_tick(robot), (uint32_t)MAX(quiet, 0));
		wait = MIN(wait, solo_tick());
		eb_watchdog_feed();
		if (eb_link_wait_event(&ev, K_MSEC(wait)) == 0) {
			if (!s.leaving) {
				on_event(&ev);
			}
			last = k_uptime_get();
		} else if (k_uptime_get() - last >= CONFIG_EB_RESYNC_TIMEOUT_MS) {
			on_quiet();
			last = k_uptime_get();
		}
	}
}
