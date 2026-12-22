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

/* Byte by byte, so the layout is little-endian whatever the host is. */
static void put_le_float(uint8_t *p, float f)
{
	uint32_t v;

	memcpy(&v, &f, sizeof(v));
	p[0] = (uint8_t)v;
	p[1] = (uint8_t)(v >> 8);
	p[2] = (uint8_t)(v >> 16);
	p[3] = (uint8_t)(v >> 24);
}

static float get_le_float(const uint8_t *p)
{
	uint32_t v = (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) |
		     ((uint32_t)p[3] << 24);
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
