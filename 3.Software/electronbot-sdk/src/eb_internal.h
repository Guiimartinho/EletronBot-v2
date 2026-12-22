/*
 * What the SDK's files share, and what its tests reach: the transports and
 * a way to connect a robot handle to any transport.
 */
#ifndef EB_INTERNAL_H_
#define EB_INTERNAL_H_

#include <stddef.h>
#include <stdint.h>

#include "eb_protocol.h"

#ifdef __cplusplus
extern "C" {
#endif

#define EB_VERSION "1.3.0"

/* Open a transport. On failure `err` (`errlen` bytes) says why, in words. */
int eb_usb_open(struct eb_transport *t, uint16_t vid, uint16_t pid, char *err, size_t errlen);
int eb_loopback_open(struct eb_transport *t, char *err, size_t errlen);

/* The emulated robot's last whole frame and extra block, and how many
 * frames it took; for a "loopback" transport only. */
int eb_loopback_peek(void *ctx, uint8_t *rgb, uint8_t extra[EB_EXTRA_BYTES], uint32_t *frames);

/* And have it notice something. */
void eb_loopback_sense(void *ctx, int event);

/* Its card has this many KB; 0: it has no card. */
void eb_loopback_card(void *ctx, uint32_t kb);

/* Connect `bot` to an open transport (the tests' own ones too); the robot
 * closes it on eb_disconnect(). */
int eb_connect_transport(eb_robot *bot, const struct eb_transport *t,
			 const struct eb_timing *timing);

/* The transport of a robot that is open. */
struct eb_transport *eb_robot_transport(eb_robot *bot);

/* How many threads wait for their turn to send a frame. */
int eb_robot_waiting(eb_robot *bot);

/* The status block AHK_GetExtraData() returns a pointer to. */
uint8_t *eb_compat_rx_block(eb_robot *bot);

#ifdef __cplusplus
}
#endif

#endif /* EB_INTERNAL_H_ */
