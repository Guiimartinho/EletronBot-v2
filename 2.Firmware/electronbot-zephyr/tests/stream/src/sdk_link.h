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
#include <stdint.h>

/* One frame through eb_protocol_send_frame(): the 240 x 240 x 3 image, six
 * joint set-points (degrees) and the motors' flag. `measured` gets the
 * angles of the frame's last status block. Returns the SDK's result: 0
 * (EB_OK) or an EB_ERR_* code. */
int sdk_send_frame(const uint8_t *frame, const float joints[6], bool enable, float measured[6]);

#endif /* SDK_LINK_H_ */
