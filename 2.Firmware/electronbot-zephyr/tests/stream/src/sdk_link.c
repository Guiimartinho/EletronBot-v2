/*
 * The host SDK's transport on the test's USB host (host.c): the SDK's
 * protocol code sends, Zephyr's host stack carries.
 */
#include <errno.h>
#include <string.h>

#include <zephyr/kernel.h>

#include "eb_protocol.h" /* the SDK's */
#include "host.h"
#include "sdk_link.h"

static int result(int err)
{
	switch (err) {
	case 0:
		return EB_OK;
	case -ETIMEDOUT:
		return EB_ERR_TIMEOUT;
	default:
		return EB_ERR_IO;
	}
}

static int usb_read(void *ctx, uint8_t *buf, size_t size, size_t *got, unsigned int timeout_ms)
{
	ARG_UNUSED(ctx);
	return result(host_read(buf, size, got, K_MSEC(timeout_ms)));
}

static int usb_write(void *ctx, const uint8_t *data, size_t len, unsigned int timeout_ms)
{
	ARG_UNUSED(ctx);
	return result(host_write(data, len, K_MSEC(timeout_ms)));
}

static const struct eb_transport usb = {
	.name = "zephyr-usbh",
	.read = usb_read,
	.write = usb_write,
	.close = NULL,
	.ctx = NULL,
};

int sdk_send_frame(const uint8_t *frame, const float joints[6], bool enable, float measured[6])
{
	static const struct eb_timing timing = EB_TIMING_DEFAULT;
	uint8_t extra[EB_EXTRA_BYTES] = { 0 };
	uint8_t status[EB_STATUS_BYTES];
	int r;

	eb_extra_pack(extra, joints, enable ? 1 : 0);
	r = eb_protocol_send_frame(&usb, frame, extra, status, &timing);
	if (r == EB_OK) {
		eb_extra_unpack(status, measured);
	}
	return r;
}

int sdk_ask(const struct sdk_message *message, uint8_t answer[512], size_t *len)
{
	static const struct eb_timing timing = EB_TIMING_DEFAULT;
	static struct eb_answer got;
	static uint16_t number;
	const struct eb_message m = {
		.what = message->what,
		.offset = message->offset,
		.total = message->total,
		.name = message->name,
		.data = message->data,
		.size = message->size,
	};
	int r = eb_protocol_ask(&usb, &m, ++number, &got, &timing);

	memcpy(answer, got.bytes, sizeof(got.bytes));
	*len = got.len;
	return r;
}
