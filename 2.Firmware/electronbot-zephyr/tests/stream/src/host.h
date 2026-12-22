/*
 * The PC side, on Zephyr's USB host stack and the virtual USB bus: the same
 * transfers as the host SDKs (3.Software/electronbot-sdk, and the original
 * ElectronBotSDK-LowLevel's SyncTask).
 */
#ifndef HOST_H_
#define HOST_H_

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include <zephyr/kernel.h>
#include <zephyr/usb/usbh.h>

int host_init(void);
struct usb_device *host_wait_device(k_timeout_t timeout);
bool host_has_device(void);

int host_get_descriptor(uint8_t type, uint8_t index, uint16_t lang,
			uint8_t *out, size_t size, size_t *len);

/* Choose a configuration: with 0 the device is not in use by any program. */
int host_configure(uint8_t configuration);

/* A vendor request to the device with a data stage to the host, as Windows
 * sends for the Microsoft OS 2.0 descriptor set; a stall is an error. */
int host_vendor_in(uint8_t request, uint16_t value, uint16_t index,
		   uint8_t *out, size_t size, size_t *len);

/* Bulk IN on 0x81 / OUT on 0x01; return the transfer's error code. */
int host_read(uint8_t *out, size_t size, size_t *len, k_timeout_t timeout);
int host_write(const uint8_t *data, size_t len, k_timeout_t timeout);

/* One chunk as the SDK sends it: read 32 status bytes, then 84 x 512 bytes,
 * then 224 bytes (the last 192 pixel bytes and the 32 extra bytes). */
int host_send_chunk(const uint8_t *frame, int chunk, const uint8_t extra[32],
		    uint8_t status[32]);

/* A whole frame (SyncTask); `status` gets the 4 status packets. */
int host_sync(const uint8_t *frame, const uint8_t extra[32], uint8_t status[4][32]);

#endif /* HOST_H_ */
