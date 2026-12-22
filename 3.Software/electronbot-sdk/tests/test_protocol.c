/*
 * The wire protocol against a scripted transport that records every
 * transfer: the order and sizes the original SDK used, the bytes of the
 * frame and of the extra block where the firmware expects them, and what
 * happens when the robot is slow, odd or gone.
 */
#include "eb_protocol.h"
#include "eb_test.h"

enum reply { REPLY_OK, REPLY_TIMEOUT, REPLY_SHORT, REPLY_GONE };

struct fake {
	char ops[64];                  /* 'r' read, 'w' write */
	size_t sizes[64];
	int n;
	enum reply script[64];         /* the answer to each read; OK past the end */
	int reads;
	int fail_write;                /* 1-based index of the write that fails */
	int writes;
	unsigned char written[EB_FRAME_BYTES + 4 * EB_EXTRA_BYTES];
	size_t written_len;
};

static void log_op(struct fake *f, char op, size_t size)
{
	if (f->n < 64) {
		f->ops[f->n] = op;
		f->sizes[f->n] = size;
		f->n++;
	}
}

static int fake_read(void *ctx, uint8_t *buf, size_t size, size_t *got, unsigned int timeout_ms)
{
	struct fake *f = ctx;
	enum reply reply = f->reads < 64 ? f->script[f->reads] : REPLY_OK;
	float joints[EB_JOINT_COUNT];

	(void)timeout_ms;
	f->reads++;
	log_op(f, 'r', size);
	*got = 0;
	switch (reply) {
	case REPLY_TIMEOUT:
		return EB_ERR_TIMEOUT;
	case REPLY_GONE:
		return EB_ERR_DISCONNECTED;
	case REPLY_SHORT:
		memset(buf, 0, 8);
		*got = 8;
		return EB_OK;
	default:
		/* Each status carries its number in every joint. */
		for (int j = 0; j < EB_JOINT_COUNT; j++) {
			joints[j] = (float)f->reads;
		}
		memset(buf, 0, EB_STATUS_BYTES);
		eb_extra_pack(buf, joints, 0);
		*got = EB_STATUS_BYTES;
		return EB_OK;
	}
}

static int fake_write(void *ctx, const uint8_t *data, size_t len, unsigned int timeout_ms)
{
	struct fake *f = ctx;

	(void)timeout_ms;
	f->writes++;
	log_op(f, 'w', len);
	if (f->writes == f->fail_write) {
		return EB_ERR_TIMEOUT;
	}
	if (f->written_len + len <= sizeof(f->written)) {
		memcpy(f->written + f->written_len, data, len);
		f->written_len += len;
	}
	return EB_OK;
}

static struct fake fake;
static struct eb_transport transport = { "fake", fake_read, fake_write, NULL, &fake, 0 };
static const struct eb_timing fast = { 1, 5, 10, 1, 4 };
static unsigned char frame[EB_FRAME_BYTES];

static void reset(void)
{
	memset(&fake, 0, sizeof(fake));
}

static void test_sizes_are_the_original_ones(void)
{
	CHECK_EQ(EB_FRAME_BYTES, 172800);
	CHECK_EQ(EB_CHUNK_BODY_BYTES, 84 * 512);
	CHECK_EQ(EB_TAIL_IMAGE_BYTES, 192);
	CHECK_EQ(EB_TAIL_BYTES, 224);
	CHECK_EQ(EB_CHUNKS * (EB_CHUNK_BODY_BYTES + EB_TAIL_IMAGE_BYTES), EB_FRAME_BYTES);
	/* The tail is short at full and high speed: it ends the transfer. */
	CHECK(EB_TAIL_BYTES % 64 != 0 && EB_TAIL_BYTES < 512);
}

static void test_a_frame_is_four_chunks_in_order(void)
{
	unsigned char extra[EB_EXTRA_BYTES], status[EB_STATUS_BYTES];

	reset();
	test_fill_frame(frame, sizeof(frame), 1);
	for (int i = 0; i < EB_EXTRA_BYTES; i++) {
		extra[i] = (unsigned char)(0xA0 + i);
	}
	CHECK_EQ(eb_protocol_send_frame(&transport, frame, extra, status, &fast), EB_OK);

	CHECK_EQ(fake.n, 12);
	for (int c = 0; c < EB_CHUNKS; c++) {
		CHECK(fake.ops[3 * c] == 'r');
		CHECK_EQ(fake.sizes[3 * c], EB_STATUS_READ_BYTES);
		CHECK(fake.ops[3 * c + 1] == 'w');
		CHECK_EQ(fake.sizes[3 * c + 1], 43008);
		CHECK(fake.ops[3 * c + 2] == 'w');
		CHECK_EQ(fake.sizes[3 * c + 2], 224);
	}

	/* The written stream is, per chunk, its 43200 pixel bytes then the
	 * extra block: put the frame back together and compare. */
	CHECK_EQ(fake.written_len, EB_FRAME_BYTES + 4 * EB_EXTRA_BYTES);
	for (int c = 0; c < EB_CHUNKS; c++) {
		const unsigned char *out = fake.written + c * (EB_CHUNK_IMAGE_BYTES + EB_EXTRA_BYTES);

		CHECK(memcmp(out, frame + c * EB_CHUNK_IMAGE_BYTES, EB_CHUNK_IMAGE_BYTES) == 0);
		CHECK(memcmp(out + EB_CHUNK_IMAGE_BYTES, extra, EB_EXTRA_BYTES) == 0);
	}
}

static void test_the_last_status_is_kept(void)
{
	unsigned char extra[EB_EXTRA_BYTES] = { 0 }, status[EB_STATUS_BYTES];
	float joints[EB_JOINT_COUNT];

	reset();
	CHECK_EQ(eb_protocol_send_frame(&transport, frame, extra, status, &fast), EB_OK);
	eb_extra_unpack(status, joints);
	CHECK(joints[0] == 4.0f && joints[5] == 4.0f);
}

static void test_a_late_status_is_waited_for(void)
{
	unsigned char extra[EB_EXTRA_BYTES] = { 0 }, status[EB_STATUS_BYTES];

	reset();
	fake.script[0] = REPLY_TIMEOUT;
	fake.script[1] = REPLY_TIMEOUT;
	CHECK_EQ(eb_protocol_send_chunk(&transport, frame, 0, extra, status, &fast), EB_OK);
	CHECK_EQ(fake.reads, 3);
	CHECK_EQ(fake.writes, 2);
}

static void test_a_silent_robot_times_out(void)
{
	unsigned char extra[EB_EXTRA_BYTES] = { 0 }, status[EB_STATUS_BYTES];

	reset();
	for (int i = 0; i < 64; i++) {
		fake.script[i] = REPLY_TIMEOUT;
	}
	CHECK_EQ(eb_protocol_send_frame(&transport, frame, extra, status, &fast), EB_ERR_TIMEOUT);
	CHECK_EQ(fake.reads, (int)fast.status_attempts);
	CHECK_EQ(fake.writes, 0);
}

static void test_odd_status_blocks_are_an_error(void)
{
	unsigned char extra[EB_EXTRA_BYTES] = { 0 }, status[EB_STATUS_BYTES];

	reset();
	for (int i = 0; i < 64; i++) {
		fake.script[i] = REPLY_SHORT;
	}
	CHECK_EQ(eb_protocol_send_chunk(&transport, frame, 0, extra, status, &fast), EB_ERR_IO);
	CHECK_EQ(fake.writes, 0);
}

static void test_a_robot_that_went_away_stops_the_frame_at_once(void)
{
	unsigned char extra[EB_EXTRA_BYTES] = { 0 }, status[EB_STATUS_BYTES];

	reset();
	fake.script[2] = REPLY_GONE;   /* the third chunk's status */
	CHECK_EQ(eb_protocol_send_frame(&transport, frame, extra, status, &fast),
		 EB_ERR_DISCONNECTED);
	CHECK_EQ(fake.reads, 3);
	CHECK_EQ(fake.writes, 4);
}

static void test_a_failed_write_stops_the_frame(void)
{
	unsigned char extra[EB_EXTRA_BYTES] = { 0 }, status[EB_STATUS_BYTES];

	reset();
	fake.fail_write = 3;     /* the second chunk's body */
	CHECK_EQ(eb_protocol_send_frame(&transport, frame, extra, status, &fast), EB_ERR_TIMEOUT);
	CHECK_EQ(fake.writes, 3);
	CHECK_EQ(fake.reads, 2);
}

static void test_bad_chunk_numbers_are_refused(void)
{
	unsigned char extra[EB_EXTRA_BYTES] = { 0 }, status[EB_STATUS_BYTES];

	reset();
	CHECK_EQ(eb_protocol_send_chunk(&transport, frame, -1, extra, status, &fast), EB_ERR_INVALID);
	CHECK_EQ(eb_protocol_send_chunk(&transport, frame, 4, extra, status, &fast), EB_ERR_INVALID);
	CHECK_EQ(fake.n, 0);
}

static void test_extra_block_layout(void)
{
	const float joints[EB_JOINT_COUNT] = { 1.0f, -2.5f, 0.0f, 90.0f, -90.0f, 0.5f };
	/* IEEE-754 single precision, little-endian. */
	static const unsigned char expected[25] = {
		0x01,
		0x00, 0x00, 0x80, 0x3f,  0x00, 0x00, 0x20, 0xc0,  0x00, 0x00, 0x00, 0x00,
		0x00, 0x00, 0xb4, 0x42,  0x00, 0x00, 0xb4, 0xc2,  0x00, 0x00, 0x00, 0x3f,
	};
	unsigned char extra[EB_EXTRA_BYTES];
	float back[EB_JOINT_COUNT];

	memset(extra, 0xee, sizeof(extra));
	eb_extra_pack(extra, joints, 1);
	CHECK(memcmp(extra, expected, sizeof(expected)) == 0);
	for (int i = 25; i < EB_EXTRA_BYTES; i++) {
		CHECK_EQ(extra[i], 0xee);   /* bytes 25 to 31 are left alone */
	}
	eb_extra_unpack(extra, back);
	CHECK(memcmp(back, joints, sizeof(back)) == 0);

	eb_extra_pack(extra, joints, 7);
	CHECK_EQ(extra[0], 1);
	eb_extra_pack(extra, joints, 0);
	CHECK_EQ(extra[0], 0);
}

/* A robot that says what the test wants, and keeps what it is told. */
struct teller {
	const uint8_t *says[8];        /* in turn; NULL: nothing in time */
	size_t sizes[8];
	int reads, count;
	size_t writes[8];
	int written;
	uint8_t got[EB_MESSAGE_HEAD + EB_MESSAGE_DATA + 64];
	size_t len;
	int gone_at;                   /* 1-based index of the write that finds it gone */
};
static struct teller teller;

static int teller_read(void *ctx, uint8_t *buf, size_t size, size_t *got, unsigned int timeout_ms)
{
	struct teller *t = ctx;
	int i = t->reads++;

	(void)timeout_ms;
	*got = 0;
	if (i >= t->count || t->says[i] == NULL) {
		return i >= t->count ? EB_ERR_DISCONNECTED : EB_ERR_TIMEOUT;
	}
	CHECK(t->sizes[i] <= size);
	memcpy(buf, t->says[i], t->sizes[i]);
	*got = t->sizes[i];
	return EB_OK;
}

static int teller_write(void *ctx, const uint8_t *data, size_t len, unsigned int timeout_ms)
{
	struct teller *t = ctx;

	(void)timeout_ms;
	if (t->gone_at == t->written + 1) {
		return EB_ERR_DISCONNECTED;
	}
	CHECK(t->written < 3 && t->len + len <= sizeof(t->got));
	t->writes[t->written++] = len;
	memcpy(t->got + t->len, data, len);
	t->len += len;
	return EB_OK;
}

static const struct eb_transport to_teller = { "teller", teller_read, teller_write, NULL, &teller,
					       EB_RELEASE_MESSAGES };
static const uint8_t a_status[EB_STATUS_BYTES] = { 0 };

static void say(const uint8_t *what, size_t size)
{
	teller.says[teller.count] = what;
	teller.sizes[teller.count++] = size;
}

static void test_a_message_is_one_transfer(void)
{
	static const uint8_t answer[64] = { 'E', 'B', 'A', '1', EB_MESSAGE_WRITE, 5, 0x34, 0x12, 1, 2, 3, 4 };
	static uint8_t data[EB_MESSAGE_DATA];
	struct eb_answer got;

	test_fill_frame(data, sizeof(data), 9);
	/* Every size that is near a boundary of its packets. */
	for (size_t size = 0; size <= sizeof(data); size += size < 1200 || size > sizeof(data) - 600 ? 1 : 499) {
		const struct eb_message m = { EB_MESSAGE_WRITE, 0x01020304, 0x0a0b0c0d, "wave.ebc", data, size };
		const uint8_t head[] = {
			'E', 'B', 'M', '1', 4, 0, 0x34, 0x12, 4, 3, 2, 1, 0x0d, 0x0c, 0x0b, 0x0a,
			(uint8_t)size, (uint8_t)(size >> 8), 0, 0, 0, 0, 0, 0,
			'w', 'a', 'v', 'e', '.', 'e', 'b', 'c', 0,
		};

		memset(&teller, 0, sizeof(teller));
		say(a_status, sizeof(a_status));
		say(answer, sizeof(answer));
		CHECK_EQ(eb_protocol_ask(&to_teller, &m, 0x1234, &got, &fast), EB_OK);
		CHECK_EQ(got.result, 5);
		CHECK_EQ(eb_answer_value(&got, 1), 0x04030201);
		CHECK(memcmp(teller.got, head, sizeof(head)) == 0);
		CHECK(memcmp(teller.got + EB_MESSAGE_HEAD, data, size) == 0);
		/* Whole packets, then one that is short at any speed. */
		for (int i = 0; i < teller.written - 1; i++) {
			CHECK_EQ(teller.writes[i] % 512, 0);
		}
		CHECK(teller.writes[teller.written - 1] < 512 && teller.writes[teller.written - 1] % 64 != 0);
		CHECK(teller.len >= EB_MESSAGE_HEAD + size && teller.len <= EB_MESSAGE_HEAD + size + 4);
		CHECK(teller.len < EB_CHUNK_IMAGE_BYTES);
	}
}

static void test_the_answer_may_not_be_the_first_thing(void)
{
	static const uint8_t answer[100] = { 'E', 'B', 'A', '1', EB_MESSAGE_LIST, 0, 7, 0, [96] = 9, [99] = 1 };
	static const uint8_t to_another[64] = { 'E', 'B', 'A', '1', EB_MESSAGE_LIST, 0, 6, 0 };
	static const uint8_t of_another[64] = { 'E', 'B', 'A', '1', EB_MESSAGE_ABOUT, 0, 7, 0 };
	const struct eb_message m = { EB_MESSAGE_LIST, 0, 0, NULL, NULL, 0 };
	struct eb_answer got;

	/* The answer that a program did not wait for, even before the status. */
	memset(&teller, 0, sizeof(teller));
	say(to_another, sizeof(to_another));
	say(NULL, 0);
	say(a_status, sizeof(a_status));
	say(of_another, sizeof(of_another));
	say(NULL, 0);
	say(a_status, sizeof(a_status));
	say(answer, sizeof(answer));
	CHECK_EQ(eb_protocol_ask(&to_teller, &m, 7, &got, &fast), EB_OK);
	CHECK_EQ(teller.written, 1);
	CHECK_EQ(teller.writes[0], EB_MESSAGE_HEAD);
	CHECK_EQ(got.len, sizeof(answer));
	CHECK_EQ(eb_answer_value(&got, 23), 0x01000009);
	CHECK_EQ(eb_answer_value(&got, 24), 0);

	/* One that does not come. */
	memset(&teller, 0, sizeof(teller));
	for (int i = 0; i < 8; i++) {
		say(a_status, sizeof(a_status));
	}
	CHECK_EQ(eb_protocol_ask(&to_teller, &m, 7, &got, &fast), EB_ERR_TIMEOUT);
	CHECK_EQ(teller.reads, 1 + (int)fast.answer_attempts);
}

static void test_messages_that_do_not_arrive(void)
{
	static uint8_t data[EB_MESSAGE_DATA + 1];
	char name[EB_MESSAGE_NAME + 1];
	struct eb_message m = { EB_MESSAGE_WRITE, 0, 0, name, data, sizeof(data) };
	struct eb_answer got;

	/* These are never sent. */
	memset(&teller, 0, sizeof(teller));
	memset(name, 'a', sizeof(name));
	name[EB_MESSAGE_NAME] = '\0';
	CHECK_EQ(eb_protocol_ask(&to_teller, &m, 1, &got, &fast), EB_ERR_INVALID);
	m.size--;
	CHECK_EQ(eb_protocol_ask(&to_teller, &m, 1, &got, &fast), EB_ERR_INVALID);
	CHECK_EQ(teller.reads, 0);
	name[EB_MESSAGE_NAME - 1] = '\0';

	/* The robot goes away: before it, in each of its pieces, and before the answer. */
	CHECK_EQ(eb_protocol_ask(&to_teller, &m, 1, &got, &fast), EB_ERR_DISCONNECTED);
	for (int i = 1; i <= 4; i++) {
		memset(&teller, 0, sizeof(teller));
		say(a_status, sizeof(a_status));
		teller.gone_at = i;
		CHECK_EQ(eb_protocol_ask(&to_teller, &m, 1, &got, &fast), EB_ERR_DISCONNECTED);
		CHECK_EQ(teller.written, i - 1);
	}
	CHECK(memcmp(teller.got + 24, name, sizeof(name) - 1) == 0);
}

int main(void)
{
	RUN(test_sizes_are_the_original_ones);
	RUN(test_a_frame_is_four_chunks_in_order);
	RUN(test_the_last_status_is_kept);
	RUN(test_a_late_status_is_waited_for);
	RUN(test_a_silent_robot_times_out);
	RUN(test_odd_status_blocks_are_an_error);
	RUN(test_a_robot_that_went_away_stops_the_frame_at_once);
	RUN(test_a_failed_write_stops_the_frame);
	RUN(test_bad_chunk_numbers_are_refused);
	RUN(test_extra_block_layout);
	RUN(test_a_message_is_one_transfer);
	RUN(test_the_answer_may_not_be_the_first_thing);
	RUN(test_messages_that_do_not_arrive);
	return test_failures();
}
