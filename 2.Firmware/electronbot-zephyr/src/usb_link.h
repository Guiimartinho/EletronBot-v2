/*
 * USB link to the host.
 *
 * High speed through the USB3300 ULPI PHY, with the original firmware's VID
 * 0x1001, PID 0x8023 and strings, and one vendor-specific interface with
 * its bulk endpoints 0x01 (OUT) and 0x81 (IN). Windows binds WinUSB to it
 * by itself (Microsoft OS 2.0 descriptors). The host SDK
 * (3.Software/electronbot-sdk) and the original one (USBInterface.dll over
 * libusb-win32) both claim interface 0 and use the two endpoints.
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
	EB_LINK_SENT,         /* the host read what was sent (or it was cancelled: err) */
	EB_LINK_CHUNK,        /* an OUT transfer finished in buffer `buf` (or was cancelled: err) */
	EB_LINK_ANSWER,       /* there is an answer to the last message (messages.h) */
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

/* Leave the bus, as if the cable were unplugged. */
void eb_link_leave(void);

/* Queue a status packet, or an answer, on the bulk IN endpoint. */
int eb_link_send(const uint8_t *data, size_t len);

/* From any thread: the event EB_LINK_ANSWER. */
void eb_link_answered(void);

/* Queue receive buffer `idx` on the bulk OUT endpoint; the transfer ends with
 * the host's short packet (224 bytes) or when the buffer is full. */
int eb_link_arm(uint8_t idx);

uint8_t *eb_link_buffer(uint8_t idx);

#endif /* ELECTRONBOT_USB_LINK_H_ */
