/*
 * The host SDK's protocol code (3.Software/electronbot-sdk/src/eb_protocol.c)
 * as the test's PC, on the virtual USB bus: the SDK and the firmware
 * checked against each other.
 *
 * sdk_link.c is a translation unit of its own because the SDK's headers and
 * the firmware's define the same names (EB_EP_OUT, EB_CHUNKS, ...).
 */
#ifndef SDK_LINK_H_
#define SDK_LINK_H_

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* One frame through eb_protocol_send_frame(): the 240 x 240 x 3 image, six
 * joint set-points (degrees) and the motors' flag. `measured` gets the
 * angles of the frame's last status block. Returns the SDK's result: 0
 * (EB_OK) or an EB_ERR_* code. */
int sdk_send_frame(const uint8_t *frame, const float joints[6], bool enable, float measured[6]);

/* One message through eb_protocol_ask(), and all the bytes of its answer (512 at most).
 * Returns the SDK's result; what the robot says of it is in the answer. */
struct sdk_message {
	uint8_t what;
	uint32_t offset, total;
	const char *name;
	const uint8_t *data;
	size_t size;
};
int sdk_ask(const struct sdk_message *message, uint8_t answer[512], size_t *len);

#endif /* SDK_LINK_H_ */
