/*
 * USB link to the host.
 *
 * The device presents itself exactly as the original firmware did (ST's
 * CDC-ACM class, high speed through the USB3300 ULPI PHY): VID 0x1001,
 * PID 0x8023, the same strings and the same 67-byte configuration
 * descriptor, with interrupt endpoint 0x82 and bulk endpoints 0x01 (OUT) and
 * 0x81 (IN). The host SDK (USBInterface.dll over libusb-win32) claims
 * interface 0 and uses the bulk endpoints directly, so nothing changes on
 * the PC side.
 */
#ifndef ELECTRONBOT_USB_LINK_H_
#define ELECTRONBOT_USB_LINK_H_

#include <stddef.h>
#include <stdint.h>

#include <zephyr/kernel.h>

#define EB_LINK_BUFFERS 2

enum eb_link_event_type {
	EB_LINK_CONFIGURED,   /* host selected the configuration */
	EB_LINK_UNCONFIGURED, /* reset, disconnect or configuration 0 */
	EB_LINK_STATUS_SENT,  /* the host read the status packet (or it was cancelled: err) */
	EB_LINK_CHUNK,        /* an OUT transfer finished in buffer `buf` (or was cancelled: err) */
};

struct eb_link_event {
	uint8_t type;
	uint8_t buf;
	uint16_t len;
	int err;
};

/* Register the class and descriptors, then enable the device. */
int eb_link_init(void);

/* Next event, or -EAGAIN after `timeout`. */
int eb_link_wait_event(struct eb_link_event *ev, k_timeout_t timeout);

/* Queue a status packet on the bulk IN endpoint. */
int eb_link_send_status(const uint8_t *data, size_t len);

/* Queue receive buffer `idx` on the bulk OUT endpoint; the transfer ends with
 * the host's short packet (224 bytes) or when the buffer is full. */
int eb_link_arm(uint8_t idx);

uint8_t *eb_link_buffer(uint8_t idx);

#endif /* ELECTRONBOT_USB_LINK_H_ */
