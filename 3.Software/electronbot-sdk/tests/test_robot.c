/*
 * The robot handle: frames through the emulated robot ("loopback"), what
 * stays set between frames, a frame in flight while the next is prepared,
 * and robots that time out or go away (transports made here).
 */
#include <math.h>

#include "eb_internal.h"
#include "eb_test.h"
#include "eb_thread.h"

static unsigned char image_a[EB_FRAME_BYTES], image_b[EB_FRAME_BYTES], seen[EB_FRAME_BYTES];
static const struct eb_timing fast = { 1, 3, 50 };

static void test_a_frame_reaches_the_robot(void)
{
	const float joints[EB_JOINT_COUNT] = { 10, 20, 30, -40, -50, 60 };
	unsigned char extra[EB_EXTRA_BYTES], expected[EB_EXTRA_BYTES] = { 0 };
	eb_robot *bot = eb_new();

	CHECK_EQ(eb_connect(bot, "loopback"), EB_OK);
	CHECK(eb_is_connected(bot));
	test_fill_frame(image_a, sizeof(image_a), 2);
	eb_set_image(bot, image_a);
	eb_set_joints(bot, joints, 1);
	CHECK_EQ(eb_sync(bot), EB_OK);
	CHECK_EQ(eb_wait(bot), EB_OK);
	CHECK_EQ(eb_frames(bot), 1);

	CHECK_EQ(eb_loopback_received(bot, seen, extra), EB_OK);
	CHECK(memcmp(seen, image_a, sizeof(seen)) == 0);
	eb_extra_pack(expected, joints, 1);
	CHECK(memcmp(extra, expected, sizeof(extra)) == 0);
	eb_free(bot);
}

static void test_the_image_stays_set(void)
{
	eb_robot *bot = eb_new();

	CHECK_EQ(eb_connect(bot, "loopback"), EB_OK);
	test_fill_frame(image_a, sizeof(image_a), 3);
	eb_set_image(bot, image_a);
	for (int i = 0; i < 3; i++) {
		CHECK_EQ(eb_sync(bot), EB_OK);
		CHECK_EQ(eb_wait(bot), EB_OK);
		memset(seen, 0, sizeof(seen));
		eb_loopback_received(bot, seen, NULL);
		/* The original SDK sent black every other frame here. */
		CHECK(memcmp(seen, image_a, sizeof(seen)) == 0);
	}
	CHECK_EQ(eb_frames(bot), 3);
	eb_free(bot);
}

static void test_joints_follow_when_the_motors_are_on(void)
{
	const float target[EB_JOINT_COUNT] = { 5, -10, 15, -20, 25, -30 };
	const float other[EB_JOINT_COUNT] = { 1, 1, 1, 1, 1, 1 };
	float measured[EB_JOINT_COUNT];
	unsigned char status[EB_EXTRA_BYTES];
	eb_robot *bot = eb_new();

	CHECK_EQ(eb_connect(bot, "loopback"), EB_OK);
	eb_get_joints(bot, measured);
	CHECK(measured[0] == 0 && measured[5] == 0);

	eb_set_joints(bot, target, 1);
	eb_sync(bot);
	eb_sync(bot);   /* the robot reports the move in the next frame's status */
	eb_wait(bot);
	eb_get_joints(bot, measured);
	CHECK(memcmp(measured, target, sizeof(measured)) == 0);
	eb_get_extra(bot, status);
	CHECK_EQ(status[0], 0);

	/* Motors off: the joints stay where they are. */
	eb_set_joints(bot, other, 0);
	eb_sync(bot);
	eb_sync(bot);
	eb_wait(bot);
	eb_get_joints(bot, measured);
	CHECK(memcmp(measured, target, sizeof(measured)) == 0);
	eb_free(bot);
}

static void test_raw_extra_bytes(void)
{
	const unsigned char raw[3] = { 1, 2, 3 };
	unsigned char tail[EB_EXTRA_BYTES + 1] = { 0 }, extra[EB_EXTRA_BYTES];
	eb_robot *bot = eb_new();

	CHECK_EQ(eb_connect(bot, "loopback"), EB_OK);
	CHECK_EQ(eb_set_extra(bot, tail, sizeof(tail)), EB_ERR_INVALID);
	CHECK_EQ(eb_set_extra(bot, NULL, 1), EB_ERR_INVALID);
	CHECK_EQ(eb_set_extra(bot, NULL, 0), EB_OK);
	tail[31] = 0x5a;
	CHECK_EQ(eb_set_extra(bot, tail, EB_EXTRA_BYTES), EB_OK);
	CHECK_EQ(eb_set_extra(bot, raw, sizeof(raw)), EB_OK);
	eb_sync(bot);
	eb_wait(bot);
	eb_loopback_received(bot, NULL, extra);
	CHECK(extra[0] == 1 && extra[1] == 2 && extra[2] == 3 && extra[3] == 0);
	CHECK_EQ(extra[31], 0x5a);
	eb_free(bot);
}

/* A transport that holds its first write until the test lets it go. */
struct gate {
	eb_mutex lock;
	eb_cond cond;
	int held;
	int waiting;
	struct eb_transport inner;
};

static int gate_read(void *ctx, uint8_t *buf, size_t size, size_t *got, unsigned int ms)
{
	struct gate *g = ctx;

	return g->inner.read(g->inner.ctx, buf, size, got, ms);
}

static int gate_write(void *ctx, const uint8_t *data, size_t len, unsigned int ms)
{
	struct gate *g = ctx;

	eb_mutex_lock(&g->lock);
	while (g->held) {
		g->waiting = 1;
		eb_cond_broadcast(&g->cond);
		eb_cond_wait(&g->cond, &g->lock);
	}
	eb_mutex_unlock(&g->lock);
	return g->inner.write(g->inner.ctx, data, len, ms);
}

static void gate_close(void *ctx)
{
	struct gate *g = ctx;

	g->inner.close(g->inner.ctx);
}

static void test_the_next_image_waits_for_the_next_frame(void)
{
	char err[200];
	struct gate g = { 0 };
	struct eb_transport t = { "gate", gate_read, gate_write, gate_close, &g };
	eb_robot *bot = eb_new();

	eb_mutex_init(&g.lock);
	eb_cond_init(&g.cond);
	g.held = 1;
	CHECK_EQ(eb_loopback_open(&g.inner, err, sizeof(err)), EB_OK);
	CHECK_EQ(eb_connect_transport(bot, &t, &fast), EB_OK);

	test_fill_frame(image_a, sizeof(image_a), 4);
	test_fill_frame(image_b, sizeof(image_b), 5);
	eb_set_image(bot, image_a);
	CHECK_EQ(eb_sync(bot), EB_OK);

	/* Frame 1 is stuck in its first write; set the next image meanwhile. */
	eb_mutex_lock(&g.lock);
	while (!g.waiting) {
		eb_cond_wait(&g.cond, &g.lock);
	}
	eb_mutex_unlock(&g.lock);
	eb_set_image(bot, image_b);
	eb_mutex_lock(&g.lock);
	g.held = 0;
	eb_cond_broadcast(&g.cond);
	eb_mutex_unlock(&g.lock);

	CHECK_EQ(eb_wait(bot), EB_OK);
	eb_loopback_peek(g.inner.ctx, seen, NULL, NULL);
	CHECK(memcmp(seen, image_a, sizeof(seen)) == 0);
	CHECK_EQ(eb_sync(bot), EB_OK);
	CHECK_EQ(eb_wait(bot), EB_OK);
	eb_loopback_peek(g.inner.ctx, seen, NULL, NULL);
	CHECK(memcmp(seen, image_b, sizeof(seen)) == 0);
	eb_free(bot);
	eb_cond_destroy(&g.cond);
	eb_mutex_destroy(&g.lock);
}

/* A robot that answers `good_reads` status reads, then is gone or silent. */
struct flaky {
	struct eb_transport inner;
	int reads;
	int good_reads;
	int silent_reads;   /* after good_reads: this many time out, then fine */
	int gone;           /* after good_reads (and the silence): disconnected */
	int closed;
	int overlay;        /* put these over bytes 25 to 31 of the status: */
	uint8_t bytes[7];
};

static int flaky_read(void *ctx, uint8_t *buf, size_t size, size_t *got, unsigned int ms)
{
	struct flaky *f = ctx;
	int r;

	f->reads++;
	if (f->reads > f->good_reads) {
		if (f->reads <= f->good_reads + f->silent_reads) {
			*got = 0;
			return EB_ERR_TIMEOUT;
		}
		if (f->gone) {
			*got = 0;
			return EB_ERR_DISCONNECTED;
		}
	}
	r = f->inner.read(f->inner.ctx, buf, size, got, ms);
	if (r == EB_OK && f->overlay) {
		memcpy(buf + EB_EXTRA_MARK_AT, f->bytes, sizeof(f->bytes));
	}
	return r;
}

static int flaky_write(void *ctx, const uint8_t *data, size_t len, unsigned int ms)
{
	struct flaky *f = ctx;

	return f->inner.write(f->inner.ctx, data, len, ms);
}

static void flaky_close(void *ctx)
{
	struct flaky *f = ctx;

	f->closed++;
	f->inner.close(f->inner.ctx);
}

static void connect_flaky(eb_robot *bot, struct flaky *f)
{
	char err[200];
	struct eb_transport t = { "flaky", flaky_read, flaky_write, flaky_close, f };

	CHECK_EQ(eb_loopback_open(&f->inner, err, sizeof(err)), EB_OK);
	CHECK_EQ(eb_connect_transport(bot, &t, &fast), EB_OK);
}

static void test_a_robot_that_goes_away(void)
{
	struct flaky f = { 0 };
	eb_robot *bot = eb_new();

	f.good_reads = 4;   /* one whole frame */
	f.gone = 1;
	connect_flaky(bot, &f);
	CHECK_EQ(eb_sync(bot), EB_OK);
	CHECK_EQ(eb_wait(bot), EB_OK);
	CHECK_EQ(eb_sync(bot), EB_OK);   /* frame 2 starts, and fails */
	CHECK_EQ(eb_wait(bot), EB_ERR_DISCONNECTED);
	CHECK(!eb_is_connected(bot));
	CHECK(strstr(eb_last_error(bot), "disconnected") != NULL);
	CHECK_EQ(eb_sync(bot), EB_ERR_DISCONNECTED);   /* reported once */
	CHECK_EQ(eb_sync(bot), EB_ERR_NOT_CONNECTED);
	CHECK_EQ(eb_frames(bot), 1);
	CHECK_EQ(eb_disconnect(bot), EB_OK);           /* closes the handle */
	CHECK_EQ(f.closed, 1);
	CHECK_EQ(eb_disconnect(bot), EB_ERR_NOT_CONNECTED);
	eb_free(bot);
	CHECK_EQ(f.closed, 1);
}

static void test_how_long_the_pose_is_held(void)
{
	const float joints[EB_JOINT_COUNT] = { 1, 2, 3, 4, 5, 6 };
	const struct { float seconds; int byte; } cases[] = {
		{ 0.0f, 0 }, { 0.001f, 1 }, { 0.1f, 1 }, { 1.0f, 10 }, { 2.55f, 26 }, { 25.5f, 255 },
	};
	unsigned char extra[EB_EXTRA_BYTES];
	eb_robot *bot = eb_new();

	CHECK_EQ(eb_connect(bot, "loopback"), EB_OK);
	eb_set_joints(bot, joints, 1);
	eb_sync(bot);
	eb_wait(bot);
	eb_loopback_received(bot, NULL, extra);
	CHECK(extra[EB_EXTRA_MARK_AT] == 0);          /* not asked for: as the original */
	for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
		CHECK_EQ(eb_set_hold(bot, cases[i].seconds), EB_OK);
		eb_set_joints(bot, joints, 1);        /* leaves it as it is */
		eb_sync(bot);
		eb_wait(bot);
		eb_loopback_received(bot, NULL, extra);
		CHECK_EQ(extra[EB_EXTRA_MARK_AT], EB_EXTRA_MARK);
		CHECK_EQ(extra[EB_EXTRA_HOLD_AT], cases[i].byte);
	}
	CHECK_EQ(eb_set_hold(bot, -1.0f), EB_ERR_INVALID);
	CHECK_EQ(eb_set_hold(bot, 26.0f), EB_ERR_INVALID);
	CHECK_EQ(eb_set_hold(bot, NAN), EB_ERR_INVALID);
	CHECK_EQ(eb_set_hold(NULL, 1.0f), EB_ERR_INVALID);
	eb_free(bot);
}

static void test_what_the_robot_says_of_its_joints(void)
{
	struct flaky f = { 0 };
	int blocked = -1, missing = -1, parked = -1;
	eb_robot *bot = eb_new();

	f.good_reads = 1000;
	connect_flaky(bot, &f);
	CHECK_EQ(eb_get_health(bot, &blocked, &missing, &parked), EB_ERR_NOT_SUPPORTED);
	eb_sync(bot);
	eb_wait(bot);
	CHECK_EQ(eb_get_health(bot, &blocked, &missing, &parked), EB_OK);
	CHECK(blocked == 0 && missing == 0 && parked == 0);

	f.overlay = 1;
	f.bytes[0] = EB_EXTRA_MARK;
	f.bytes[1] = EB_STATUS_PARKED | 0x80 | 0x04;
	f.bytes[2] = 0xC0 | 0x21;
	eb_sync(bot);
	eb_wait(bot);
	CHECK_EQ(eb_get_health(bot, &blocked, &missing, &parked), EB_OK);
	CHECK(blocked == 0x04 && missing == 0x21 && parked == 1);
	CHECK_EQ(eb_get_health(bot, NULL, NULL, NULL), EB_OK);

	f.bytes[0] = 0;                               /* the original firmware */
	eb_sync(bot);
	eb_wait(bot);
	CHECK_EQ(eb_get_health(bot, &blocked, &missing, &parked), EB_ERR_NOT_SUPPORTED);
	CHECK_EQ(eb_get_health(NULL, NULL, NULL, NULL), EB_ERR_INVALID);
	eb_free(bot);
}

static void test_what_the_robot_notices(void)
{
	const struct { uint8_t bytes[7]; int event, count, held, sensors; float accel[3]; } cases[] = {
		{ { EB_EXTRA_MARK, 0, 0, 0, 0, 0, 64 }, 0, 0, 0, 3, { 0, 0, 1 } },
		{ { EB_EXTRA_MARK, 0x84, 0x01, 0xAA, 0xC0, 32, 0 }, EB_EVENT_PICKED_UP, 10, 1, 3, { -1, 0.5f, 0 } },
		{ { EB_EXTRA_MARK, 0x40, 0x7F, 0xF9, 0x80, 127, 1 }, EB_EVENT_WAVE, 15, 0, EB_SENSOR_MOTION,
		  { -2, 127 / 64.0f, 1 / 64.0f } },
		{ { EB_EXTRA_MARK, 0, 0xC0, 0, 0, 0, 0 }, 0, 0, 0, 0, { 0, 0, 0 } },
	};
	struct flaky f = { 0 };
	int event = -1, count = -1, held = -1, sensors = -1, missing = -1;
	float accel[3];
	eb_robot *bot = eb_new();

	f.good_reads = 1000;
	connect_flaky(bot, &f);
	CHECK_EQ(eb_get_senses(bot, &event, &count, &held, accel, &sensors), EB_ERR_NOT_SUPPORTED);
	f.overlay = 1;
	for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
		memcpy(f.bytes, cases[i].bytes, sizeof(f.bytes));
		eb_sync(bot);
		eb_wait(bot);
		CHECK_EQ(eb_get_senses(bot, &event, &count, &held, accel, &sensors), EB_OK);
		CHECK_EQ(event, cases[i].event);
		CHECK_EQ(count, cases[i].count);
		CHECK_EQ(held, cases[i].held);
		CHECK_EQ(sensors, cases[i].sensors);
		CHECK(memcmp(accel, cases[i].accel, sizeof(accel)) == 0);
		CHECK_EQ(eb_get_senses(bot, NULL, NULL, NULL, NULL, NULL), EB_OK);
		/* The sensors' bits are not joints'. */
		CHECK_EQ(eb_get_health(bot, NULL, &missing, NULL), EB_OK);
		CHECK_EQ(missing, cases[i].bytes[2] & 0x3F);
	}
	f.bytes[0] = 0;                               /* the original firmware */
	eb_sync(bot);
	eb_wait(bot);
	CHECK_EQ(eb_get_senses(bot, &event, NULL, NULL, NULL, NULL), EB_ERR_NOT_SUPPORTED);
	CHECK_EQ(eb_get_senses(NULL, NULL, NULL, NULL, NULL, NULL), EB_ERR_INVALID);
	CHECK_EQ(eb_loopback_notice(bot, EB_EVENT_WAVE), EB_ERR_INVALID);     /* not a loopback */
	eb_free(bot);
}

static void test_the_emulated_robot_notices(void)
{
	const struct { int event; int held; } things[] = {
		{ EB_EVENT_WAVE, 0 }, { EB_EVENT_WAVE, 0 }, { EB_EVENT_PICKED_UP, 1 }, { EB_EVENT_LEFT, 1 },
		{ EB_EVENT_SHAKEN, 1 }, { EB_EVENT_PUT_DOWN, 0 },
	};
	int event, count, held, sensors;
	float accel[3];
	eb_robot *bot = eb_new();

	CHECK_EQ(eb_loopback_notice(bot, EB_EVENT_WAVE), EB_ERR_INVALID);
	CHECK_EQ(eb_connect(bot, "loopback"), EB_OK);
	eb_sync(bot);
	eb_wait(bot);
	CHECK_EQ(eb_get_senses(bot, &event, &count, &held, accel, &sensors), EB_OK);
	CHECK(event == EB_EVENT_NONE && count == 0 && held == 0);
	CHECK_EQ(sensors, EB_SENSOR_GESTURES | EB_SENSOR_MOTION);
	CHECK(accel[0] == 0 && accel[1] == 0 && accel[2] == 1);
	/* Three times over, so the count goes past 15. */
	for (int i = 0; i < 18; i++) {
		CHECK_EQ(eb_loopback_notice(bot, things[i % 6].event), EB_OK);
		eb_sync(bot);
		eb_wait(bot);
		eb_get_senses(bot, &event, &count, &held, NULL, NULL);
		CHECK_EQ(event, things[i % 6].event);
		CHECK_EQ(held, things[i % 6].held);
		CHECK_EQ(count, (i + 1) % 16);
	}
	CHECK_EQ(eb_loopback_notice(bot, EB_EVENT_NONE), EB_ERR_INVALID);
	CHECK_EQ(eb_loopback_notice(bot, EB_EVENT_SHAKEN + 1), EB_ERR_INVALID);
	CHECK_EQ(eb_loopback_notice(NULL, EB_EVENT_WAVE), EB_ERR_INVALID);
	eb_free(bot);

	for (int e = EB_EVENT_UP; e <= EB_EVENT_SHAKEN; e++) {
		CHECK(eb_event_name(e)[0] != '\0');
	}
	CHECK(strcmp(eb_event_name(EB_EVENT_WAVE), "wave") == 0);
	CHECK(strcmp(eb_event_name(EB_EVENT_SHAKEN), "shaken") == 0);
	CHECK(eb_event_name(EB_EVENT_NONE)[0] == '\0' && eb_event_name(-1)[0] == '\0' &&
	      eb_event_name(EB_EVENT_SHAKEN + 1)[0] == '\0');
}

static void test_a_slow_robot_keeps_its_link(void)
{
	struct flaky f = { 0 };
	eb_robot *bot = eb_new();

	f.good_reads = 0;
	f.silent_reads = (int)fast.status_attempts;   /* the whole first status */
	connect_flaky(bot, &f);
	CHECK_EQ(eb_sync(bot), EB_OK);
	CHECK_EQ(eb_wait(bot), EB_ERR_TIMEOUT);
	CHECK(eb_is_connected(bot));
	CHECK_EQ(eb_sync(bot), EB_ERR_TIMEOUT);   /* the frame before failed; this one goes */
	CHECK_EQ(eb_wait(bot), EB_OK);
	CHECK_EQ(eb_frames(bot), 1);
	eb_free(bot);
	CHECK_EQ(f.closed, 1);
}

static void test_calls_without_a_robot(void)
{
	const float joints[EB_JOINT_COUNT] = { 0 };
	float out[EB_JOINT_COUNT];
	eb_robot *bot = eb_new();

	CHECK_EQ(eb_sync(bot), EB_ERR_NOT_CONNECTED);
	CHECK_EQ(eb_wait(bot), EB_ERR_NOT_CONNECTED);
	CHECK_EQ(eb_disconnect(bot), EB_ERR_NOT_CONNECTED);
	CHECK(!eb_is_connected(bot));
	CHECK_EQ(eb_loopback_received(bot, seen, NULL), EB_ERR_INVALID);
	/* What is set before connecting is kept. */
	CHECK_EQ(eb_set_image(bot, image_a), EB_OK);
	CHECK_EQ(eb_set_joints(bot, joints, 1), EB_OK);
	CHECK_EQ(eb_get_joints(bot, out), EB_OK);
	eb_free(bot);

	CHECK_EQ(eb_sync(NULL), EB_ERR_INVALID);
	CHECK_EQ(eb_wait(NULL), EB_ERR_INVALID);
	CHECK_EQ(eb_connect(NULL, "loopback"), EB_ERR_INVALID);
	CHECK_EQ(eb_disconnect(NULL), EB_ERR_INVALID);
	CHECK_EQ(eb_set_image(NULL, image_a), EB_ERR_INVALID);
	CHECK_EQ(eb_set_joints(NULL, joints, 0), EB_ERR_INVALID);
	CHECK_EQ(eb_get_joints(NULL, out), EB_ERR_INVALID);
	CHECK_EQ(eb_get_extra(NULL, seen), EB_ERR_INVALID);
	CHECK_EQ(eb_loopback_received(NULL, seen, NULL), EB_ERR_INVALID);
	CHECK_EQ(eb_connect_transport(NULL, NULL, NULL), EB_ERR_INVALID);
	CHECK(!eb_is_connected(NULL));
	CHECK_EQ(eb_frames(NULL), 0);
	CHECK(eb_last_error(NULL)[0] != '\0');
	eb_free(NULL);
}

static void test_robot_addresses(void)
{
	eb_robot *bot = eb_new();
	int r;

	CHECK_EQ(eb_connect(bot, "serial"), EB_ERR_INVALID);
	CHECK(strstr(eb_last_error(bot), "unknown robot") != NULL);
	CHECK_EQ(eb_connect(bot, "usb:12"), EB_ERR_INVALID);
	CHECK_EQ(eb_connect(bot, "usb:1x:2"), EB_ERR_INVALID);
	CHECK_EQ(eb_connect(bot, "usb:10000:1"), EB_ERR_INVALID);

	/* No robot with this ID on any machine the tests run on. */
	r = eb_connect(bot, "usb:dead:beef");
#ifdef EB_WITH_LIBUSB
	CHECK_EQ(r, EB_ERR_NOT_FOUND);
#else
	CHECK_EQ(r, EB_ERR_NOT_SUPPORTED);
#endif
	CHECK(eb_last_error(bot)[0] != '\0');

	/* Connecting again closes the robot that was open. */
	CHECK_EQ(eb_connect(bot, "loopback"), EB_OK);
	CHECK_EQ(eb_connect(bot, "loopback"), EB_OK);
	CHECK_EQ(eb_last_error(bot)[0], '\0');
	eb_free(bot);
}

static void test_the_environment_picks_the_robot(void)
{
	eb_robot *bot = eb_new();

	test_setenv("ELECTRONBOT_ROBOT", "loopback");
	CHECK_EQ(eb_connect(bot, NULL), EB_OK);
	CHECK_EQ(eb_loopback_received(bot, NULL, NULL), EB_OK);
	CHECK_EQ(eb_connect(bot, ""), EB_OK);
	CHECK_EQ(eb_loopback_received(bot, NULL, NULL), EB_OK);
	test_setenv("ELECTRONBOT_ROBOT", "nowhere");
	CHECK_EQ(eb_connect(bot, NULL), EB_ERR_INVALID);
	CHECK(strstr(eb_last_error(bot), "nowhere") != NULL);
	test_setenv("ELECTRONBOT_ROBOT", "");
	eb_free(bot);
}

static void test_words_for_every_result(void)
{
	for (int r = EB_ERR_NOT_SUPPORTED; r <= EB_OK; r++) {
		CHECK(strcmp(eb_strerror(r), "unknown error") != 0);
	}
	CHECK(strcmp(eb_strerror(-100), "unknown error") == 0);
	CHECK(strcmp(eb_version(), EB_VERSION) == 0);
}

int main(void)
{
	RUN(test_a_frame_reaches_the_robot);
	RUN(test_the_image_stays_set);
	RUN(test_joints_follow_when_the_motors_are_on);
	RUN(test_raw_extra_bytes);
	RUN(test_the_next_image_waits_for_the_next_frame);
	RUN(test_a_robot_that_goes_away);
	RUN(test_how_long_the_pose_is_held);
	RUN(test_what_the_robot_says_of_its_joints);
	RUN(test_what_the_robot_notices);
	RUN(test_the_emulated_robot_notices);
	RUN(test_a_slow_robot_keeps_its_link);
	RUN(test_calls_without_a_robot);
	RUN(test_robot_addresses);
	RUN(test_the_environment_picks_the_robot);
	RUN(test_words_for_every_result);
	return test_failures();
}
