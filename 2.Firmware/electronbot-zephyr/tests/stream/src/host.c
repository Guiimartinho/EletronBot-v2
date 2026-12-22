#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/drivers/usb/uhc.h>
#include <zephyr/logging/log.h>
#include <zephyr/usb/usbh.h>

#include <usbh_ch9.h>
#include <usbh_device.h>

#include "host.h"
#include "protocol.h"

LOG_MODULE_REGISTER(test_host, LOG_LEVEL_INF);

USBH_CONTROLLER_DEFINE(test_uhs_ctx, DEVICE_DT_GET(DT_NODELABEL(zephyr_uhc0)));

static struct usb_device *udev;

static void xfer_free(struct usb_device *dev, struct uhc_transfer *xfer)
{
	struct usbh_context *const ctx = dev->ctx;

	uhc_xfer_free(ctx->dev, xfer);
}
static K_SEM_DEFINE(xfer_sem, 0, 1);
static int xfer_err;
static size_t xfer_len;
static uint8_t *xfer_dst;
static size_t xfer_dst_size;

int host_init(void)
{
	int ret = usbh_init(&test_uhs_ctx);

	if (ret == 0) {
		ret = usbh_enable(&test_uhs_ctx);
	}
	if (ret == 0) {
		ret = uhc_bus_reset(test_uhs_ctx.dev);
	}
	if (ret == 0) {
		ret = uhc_bus_resume(test_uhs_ctx.dev);
	}
	if (ret == 0) {
		ret = uhc_sof_enable(test_uhs_ctx.dev);
	}
	return ret;
}

struct usb_device *host_wait_device(k_timeout_t timeout)
{
	k_timepoint_t end = sys_timepoint_calc(timeout);

	do {
		udev = usbh_device_get_any(&test_uhs_ctx);
		if (udev != NULL && udev->actual_cfg == 1) {
			return udev;
		}
		k_msleep(10);
	} while (!sys_timepoint_expired(end));
	return NULL;
}

bool host_has_device(void)
{
	return usbh_device_get_any(&test_uhs_ctx) != NULL;
}

int host_get_descriptor(uint8_t type, uint8_t index, uint16_t lang,
			uint8_t *out, size_t size, size_t *len)
{
	struct net_buf *buf = usbh_xfer_buf_alloc(udev, size);
	int ret;

	if (buf == NULL) {
		return -ENOMEM;
	}
	ret = usbh_req_desc(udev, type, index, lang, size, buf);
	if (ret == 0) {
		*len = MIN(buf->len, size);
		memcpy(out, buf->data, *len);
	}
	usbh_xfer_buf_free(udev, buf);
	return ret;
}

int host_configure(uint8_t configuration)
{
	return usbh_req_set_cfg(udev, configuration);
}

int host_vendor_in(uint8_t request, uint16_t value, uint16_t index,
		   uint8_t *out, size_t size, size_t *len)
{
	struct net_buf *buf = usbh_xfer_buf_alloc(udev, size);
	int ret;

	if (buf == NULL) {
		return -ENOMEM;
	}
	/* bmRequestType 0xC0: device to host, vendor, recipient device */
	ret = usbh_req_setup(udev, 0xC0, request, value, index, size, buf);
	if (ret == 0) {
		*len = MIN(buf->len, size);
		memcpy(out, buf->data, *len);
	}
	usbh_xfer_buf_free(udev, buf);
	return ret;
}

static int xfer_done(struct usb_device *const dev, struct uhc_transfer *const xfer)
{
	xfer_err = xfer->err;
	xfer_len = 0;
	if (xfer->buf != NULL) {
		xfer_len = xfer->buf->len;
		if (xfer_dst != NULL) {
			memcpy(xfer_dst, xfer->buf->data, MIN(xfer_len, xfer_dst_size));
		}
		usbh_xfer_buf_free(dev, xfer->buf);
	}
	xfer_free(dev, xfer);
	k_sem_give(&xfer_sem);
	return 0;
}

static int bulk(uint8_t ep, const uint8_t *data, uint8_t *dst, size_t size,
		size_t *len, k_timeout_t timeout)
{
	struct uhc_transfer *xfer;
	struct net_buf *buf;
	int ret;

	xfer = usbh_xfer_alloc(udev, ep, xfer_done, NULL);
	if (xfer == NULL) {
		return -ENOMEM;
	}
	buf = usbh_xfer_buf_alloc(udev, size);
	if (buf == NULL) {
		xfer_free(udev, xfer);
		return -ENOMEM;
	}
	if (data != NULL) {
		net_buf_add_mem(buf, data, size);
	}
	xfer_dst = dst;
	xfer_dst_size = size;
	k_sem_reset(&xfer_sem);

	ret = usbh_xfer_buf_add(udev, xfer, buf);
	if (ret == 0) {
		ret = usbh_xfer_enqueue(udev, xfer);
	}
	if (ret != 0) {
		usbh_xfer_buf_free(udev, buf);
		xfer_free(udev, xfer);
		return ret;
	}
	if (k_sem_take(&xfer_sem, timeout) != 0) {
		usbh_xfer_dequeue(udev, xfer);
		k_sem_take(&xfer_sem, K_SECONDS(1));
		return -ETIMEDOUT;
	}
	if (len != NULL) {
		*len = xfer_len;
	}
	return xfer_err;
}

int host_read(uint8_t *out, size_t size, size_t *len, k_timeout_t timeout)
{
	return bulk(EB_EP_IN, NULL, out, size, len, timeout);
}

int host_write(const uint8_t *data, size_t len, k_timeout_t timeout)
{
	/* The host buffer pool is smaller than a chunk: send it in pieces of
	 * whole packets. The device sees the same packets as from the PC. */
	const size_t piece = 16 * EB_PACKET_SIZE;
	int ret = 0;

	for (size_t off = 0; off < len && ret == 0; off += piece) {
		ret = bulk(EB_EP_OUT, data + off, NULL, MIN(piece, len - off), NULL, timeout);
	}
	return ret;
}

int host_send_chunk(const uint8_t *frame, int chunk, const uint8_t extra[32],
		    uint8_t status[32])
{
	static uint8_t tail[EB_TAIL_SIZE];
	const uint8_t *stripe = frame + chunk * EB_CHUNK_IMAGE_BYTES;
	size_t len = 0;
	int ret;

	/* ReceivePacket: retried with 100 ms timeouts until 32 bytes arrive. */
	for (int attempt = 0; attempt < 50; attempt++) {
		ret = host_read(status, EB_STATUS_BYTES, &len, K_MSEC(100));
		if (ret == 0 && len == EB_STATUS_BYTES) {
			break;
		}
	}
	if (len != EB_STATUS_BYTES) {
		return -EIO;
	}

	ret = host_write(stripe, EB_CHUNK_BODY, K_SECONDS(2));
	if (ret != 0) {
		return ret;
	}
	memcpy(tail, stripe + EB_CHUNK_BODY, EB_TAIL_IMAGE_BYTES);
	memcpy(tail + EB_TAIL_IMAGE_BYTES, extra, EB_EXTRA_BYTES);
	return host_write(tail, sizeof(tail), K_SECONDS(2));
}

int host_sync(const uint8_t *frame, const uint8_t extra[32], uint8_t status[4][32])
{
	for (int p = 0; p < EB_CHUNKS; p++) {
		int ret = host_send_chunk(frame, p, extra, status[p]);

		if (ret != 0) {
			LOG_ERR("chunk %d failed (%d)", p, ret);
			return ret;
		}
	}
	return 0;
}
