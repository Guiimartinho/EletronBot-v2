/*
 * The ElectronBot wire protocol, host side (see eb_protocol.h).
 */
#include <string.h>

#include "eb_protocol.h"

static int read_status(const struct eb_transport *t, uint8_t status[EB_STATUS_BYTES],
		       const struct eb_timing *timing)
{
	uint8_t buf[EB_STATUS_READ_BYTES];
	int odd_size = 0;

	for (unsigned int i = 0; i < timing->status_attempts; i++) {
		size_t got = 0;
		int r = t->read(t->ctx, buf, sizeof(buf), &got, timing->status_timeout_ms);

		if (r == EB_OK && got == EB_STATUS_BYTES) {
			memcpy(status, buf, EB_STATUS_BYTES);
			return EB_OK;
		}
		if (r == EB_OK) {
			odd_size = 1;    /* not a status block: ask again */
		} else if (r != EB_ERR_TIMEOUT) {
			return r;        /* gone or broken: asking again will not help */
		}
	}
	return odd_size ? EB_ERR_IO : EB_ERR_TIMEOUT;
}

int eb_protocol_send_chunk(const struct eb_transport *t, const uint8_t *frame, int chunk,
			   const uint8_t extra[EB_EXTRA_BYTES], uint8_t status[EB_STATUS_BYTES],
			   const struct eb_timing *timing)
{
	const uint8_t *stripe;
	uint8_t tail[EB_TAIL_BYTES];
	int r;

	if (chunk < 0 || chunk >= EB_CHUNKS) {
		return EB_ERR_INVALID;
	}
	stripe = frame + (size_t)chunk * EB_CHUNK_IMAGE_BYTES;

	r = read_status(t, status, timing);
	if (r != EB_OK) {
		return r;
	}
	r = t->write(t->ctx, stripe, EB_CHUNK_BODY_BYTES, timing->write_timeout_ms);
	if (r != EB_OK) {
		return r;
	}
	memcpy(tail, stripe + EB_CHUNK_BODY_BYTES, EB_TAIL_IMAGE_BYTES);
	memcpy(tail + EB_TAIL_IMAGE_BYTES, extra, EB_EXTRA_BYTES);
	return t->write(t->ctx, tail, sizeof(tail), timing->write_timeout_ms);
}

int eb_protocol_send_frame(const struct eb_transport *t, const uint8_t *frame,
			   const uint8_t extra[EB_EXTRA_BYTES], uint8_t status[EB_STATUS_BYTES],
			   const struct eb_timing *timing)
{
	for (int chunk = 0; chunk < EB_CHUNKS; chunk++) {
		int r = eb_protocol_send_chunk(t, frame, chunk, extra, status, timing);

		if (r != EB_OK) {
			return r;
		}
	}
	return EB_OK;
}

/* A message goes out as a chunk does: whole packets, then a short one that
 * ends the transfer. The first packet has the head and the first of the data. */
static int write_message(const struct eb_transport *t, const struct eb_message *m, uint16_t number,
			 const struct eb_timing *timing)
{
	uint8_t packet[EB_STATUS_READ_BYTES] = { 'E', 'B', 'M', '1' };
	const size_t room = sizeof(packet) - EB_MESSAGE_HEAD;
	size_t first = m->size < room ? m->size : room;
	size_t middle, last;
	int r;

	packet[4] = (uint8_t)m->what;
	packet[6] = (uint8_t)number;
	packet[7] = (uint8_t)(number >> 8);
	eb_put_le32(packet + 8, m->offset);
	eb_put_le32(packet + 12, m->total);
	eb_put_le32(packet + 16, (uint32_t)m->size);
	if (m->name != NULL) {
		memcpy(packet + 24, m->name, strlen(m->name));
	}
	if (first > 0) {
		memcpy(packet + EB_MESSAGE_HEAD, m->data, first);
	}
	last = EB_MESSAGE_HEAD + first;
	if (first == room) {
		r = t->write(t->ctx, packet, sizeof(packet), timing->write_timeout_ms);
		if (r != EB_OK) {
			return r;
		}
		middle = (m->size - first) / sizeof(packet) * sizeof(packet);
		if (middle > 0) {
			r = t->write(t->ctx, m->data + first, middle, timing->write_timeout_ms);
			if (r != EB_OK) {
				return r;
			}
		}
		last = m->size - first - middle;
		memset(packet, 0, sizeof(packet));
		if (last > 0) {
			memcpy(packet, m->data + first + middle, last);
		}
	}
	/* Short at full speed too, where a packet has 64 bytes. */
	if (last % 64 == 0) {
		last += 4;
	}
	return t->write(t->ctx, packet, last, timing->write_timeout_ms);
}

int eb_protocol_ask(const struct eb_transport *t, const struct eb_message *message, uint16_t number,
		    struct eb_answer *answer, const struct eb_timing *timing)
{
	uint8_t status[EB_STATUS_BYTES];
	int r;

	if (message->size > EB_MESSAGE_DATA ||
	    (message->name != NULL && strlen(message->name) >= EB_MESSAGE_NAME)) {
		return EB_ERR_INVALID;
	}
	r = read_status(t, status, timing);
	if (r == EB_OK) {
		r = write_message(t, message, number, timing);
	}
	if (r != EB_OK) {
		return r;
	}
	/* What comes before it is of no use: a status, or the answer to a program
	 * that did not wait for it. */
	for (unsigned int i = 0; i < timing->answer_attempts; i++) {
		const uint8_t *a = answer->bytes;

		memset(answer, 0, sizeof(*answer));
		r = t->read(t->ctx, answer->bytes, sizeof(answer->bytes), &answer->len,
			    timing->answer_timeout_ms);
		if (r != EB_OK && r != EB_ERR_TIMEOUT) {
			return r;
		}
		if (r == EB_OK && answer->len >= EB_ANSWER_LEAST && memcmp(a, "EBA1", 4) == 0 &&
		    a[4] == message->what && (a[6] | a[7] << 8) == number) {
			answer->result = a[5];
			return EB_OK;
		}
	}
	return EB_ERR_TIMEOUT;
}

uint32_t eb_answer_value(const struct eb_answer *answer, int which)
{
	size_t at = 8 + 4 * (size_t)(which - 1);

	return at + 4 <= answer->len ? eb_get_le32(answer->bytes + at) : 0;
}

/* Byte by byte, so the layout is little-endian whatever the host is. */
void eb_put_le32(uint8_t *p, uint32_t value)
{
	p[0] = (uint8_t)value;
	p[1] = (uint8_t)(value >> 8);
	p[2] = (uint8_t)(value >> 16);
	p[3] = (uint8_t)(value >> 24);
}

uint32_t eb_get_le32(const uint8_t *p)
{
	return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) |
	       ((uint32_t)p[3] << 24);
}

static void put_le_float(uint8_t *p, float f)
{
	uint32_t v;

	memcpy(&v, &f, sizeof(v));
	eb_put_le32(p, v);
}

static float get_le_float(const uint8_t *p)
{
	uint32_t v = eb_get_le32(p);
	float f;

	memcpy(&f, &v, sizeof(f));
	return f;
}

void eb_extra_pack(uint8_t extra[EB_EXTRA_BYTES], const float joints[EB_JOINT_COUNT], int enable)
{
	extra[0] = enable ? 1 : 0;
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		put_le_float(extra + 1 + 4 * j, joints[j]);
	}
}

void eb_extra_unpack(const uint8_t block[EB_EXTRA_BYTES], float joints[EB_JOINT_COUNT])
{
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		joints[j] = get_le_float(block + 1 + 4 * j);
	}
}
