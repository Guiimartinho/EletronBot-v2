/*
 * ElectronBot USB wire protocol - byte-compatible with the original host SDK.
 *
 * This is the keystone of the Zephyr port: the host (ElectronBotSDK-LowLevel)
 * is unchanged, so the firmware MUST reproduce this framing exactly.
 *
 * One face frame = 240 x 240 x 3 (RGB888) = 172800 bytes, sent in 4 chunks.
 * Per chunk, the host:
 *   1. reads 32 bytes on EP IN  (the device "request" + telemetry channel),
 *   2. writes 84 x 512 = 43008 bytes of image on EP OUT,
 *   3. writes a 224-byte tail (192 image bytes + 32 extra-data bytes).
 * 4 * (43008 + 192) = 172800 = one full frame.
 *
 * The 224-byte short packet is the end-of-frame delimiter the firmware keys on
 * to swap its receive ping-pong buffer.
 *
 * The 32-byte extra-data block (host -> device, in the tail; device -> host, in
 * the IN request) carries servo data:
 *   byte[0]      = enable flag (1 = drive servos)
 *   byte[1..24]  = 6 IEEE-754 little-endian float joint set-points / measured
 *   byte[25..31] = zeros in the original. This firmware uses them when byte 25 is
 *                  EB_EXTRA_MARK, so programs made for the original still work:
 *
 *     host -> device   byte[26]     = how long to hold the pose with no frames coming,
 *                                     in tenths of a second; 0: for ever
 *     device -> host   byte[26]     = bits 0..5: the joint is blocked and gave way;
 *                                     bit 6: at rest, because the host went quiet;
 *                                     bit 7: somebody has the robot in their hands
 *                      byte[27]     = bits 0..5: the joint's servo does not answer;
 *                                     bit 6: nor the gesture sensor; bit 7: nor the
 *                                     motion sensor
 *                      byte[28]     = bits 0..3: the last thing it noticed (enum eb_event,
 *                                     senses.h); bits 4..7: one more with each, so the
 *                                     host sees every one
 *                      byte[29..31] = the acceleration forwards, to its left and up,
 *                                     int8 in 1/64 g. Standing still: 0, 0, 64
 *
 * Between two frames the host may also send a message, which the original firmware does
 * not know; bcdDevice tells whether this one does (3.10 and later). It reads a status, as
 * before a chunk, and then writes a single transfer, not as long as a chunk's and not a
 * whole number of packets (some more bytes at its end do no harm). The numbers are
 * little-endian:
 *
 *   "EBM1", what (1), 0 (1), a number (2), offset (4), total (4), size (4), 0 (4),
 *   name (56, ends with a zero), and `size` bytes of data, 40960 at most
 *
 * The next thing it reads that begins with "EBA1" is the answer. In all it has from 64 to
 * 480 bytes, never a whole number of packets:
 *
 *   "EBA1", what (1), result (1), the number (2), value 1 (4), value 2 (4), ...
 *
 *   ABOUT    value 1: the firmware's version, 0x00MMmmpp; value 2: what it can do
 *            (EB_CAN_*); 3 and 4: the card's size and what is free of it, in KB (0: no
 *            card); 5: which build this is, the beginning of its SHA-256 (0: it does not
 *            know); 6: enum eb_update_state
 *   LIST     the clips on the card, from number `offset` on. Value 1: how many there are;
 *            value 2: how many are here. Each: its bytes (4), what it answers to (1, enum
 *            eb_event; 0: none), the length of its name (1) and its name
 *   REMOVE   the clip `name`
 *   WRITE    a piece of the clip `name`, which has `total` bytes: `size` of them, from
 *            `offset` on. The pieces come in order; with the last one the clip is there,
 *            instead of one that had the same name
 *   UPDATE   a piece of a new firmware (update.h), in the same way, with no name. All but the
 *            last have a multiple of 4 bytes. With the last one the robot checks it, and it
 *            starts with the next restart
 *   RESTART  once the host has read this answer the robot goes to rest, leaves the USB and
 *            restarts
 */
#ifndef ELECTRONBOT_PROTOCOL_H_
#define ELECTRONBOT_PROTOCOL_H_

#include <stdint.h>

/* USB identity - must match the host defaults (electron_low_level.h). */
#define EB_USB_VID            0x1001
#define EB_USB_PID            0x8023
#define EB_USB_MANUFACTURER   "Pengzhihui"
#define EB_USB_PRODUCT        "ElectronBot@PZH"

/* Bulk endpoints (host view): OUT 0x01 (host->dev), IN 0x81 (dev->host). */
#define EB_EP_OUT             0x01
#define EB_EP_IN              0x81

/* Display geometry. */
#define EB_LCD_W              240
#define EB_LCD_H              240
#define EB_BYTES_PER_PIXEL    3
#define EB_FRAME_BYTES        (EB_LCD_W * EB_LCD_H * EB_BYTES_PER_PIXEL) /* 172800 */

/* Framing. */
#define EB_CHUNKS             4
#define EB_CHUNK_PACKETS      84
#define EB_PACKET_SIZE        512
#define EB_CHUNK_BODY         (EB_CHUNK_PACKETS * EB_PACKET_SIZE)        /* 43008 */
#define EB_TAIL_SIZE          224
#define EB_TAIL_IMAGE_BYTES   192
#define EB_EXTRA_BYTES        32
#define EB_CHUNK_IMAGE_BYTES  (EB_CHUNK_BODY + EB_TAIL_IMAGE_BYTES)     /* 43200 */

/* One LCD stripe rendered per chunk: 60 rows x 240 x 3 = 43200 bytes. */
#define EB_STRIPE_ROWS        (EB_LCD_H / EB_CHUNKS)                    /* 60 */
#define EB_STRIPE_BYTES       (EB_STRIPE_ROWS * EB_LCD_W * EB_BYTES_PER_PIXEL)

/* Servo channel layout inside the 32-byte extra-data block. */
#define EB_JOINT_COUNT        6
#define EB_EXTRA_ENABLE_OFF   0
#define EB_EXTRA_JOINTS_OFF   1   /* 6 * float32, little-endian */

/* What this firmware adds in the bytes the original leaves at 0. */
#define EB_EXTRA_MARK         0xEB
#define EB_EXTRA_MARK_OFF     25
#define EB_EXTRA_HOLD_OFF     26  /* host -> device */
#define EB_STATUS_FLAGS_OFF   26  /* device -> host */
#define EB_STATUS_PARKED      0x40
#define EB_STATUS_HELD        0x80
#define EB_STATUS_MISSING_OFF 27
#define EB_STATUS_NO_GESTURES 0x40
#define EB_STATUS_NO_MOTION   0x80
#define EB_STATUS_EVENT_OFF   28
#define EB_STATUS_ACCEL_OFF   29

/* Messages, and their answers. */
#define EB_FIRMWARE_VERSION   0x030200 /* 3.2.0, as the file VERSION says */
#define EB_USB_BCD_DEVICE     0x0320
#define EB_MESSAGE_MAGIC      "EBM1"
#define EB_MESSAGE_WHAT_OFF   4
#define EB_MESSAGE_NUMBER_OFF 6
#define EB_MESSAGE_OFFSET_OFF 8
#define EB_MESSAGE_TOTAL_OFF  12
#define EB_MESSAGE_SIZE_OFF   16
#define EB_MESSAGE_NAME_OFF   24
#define EB_MESSAGE_NAME       56
#define EB_MESSAGE_HEAD       80
#define EB_MESSAGE_DATA       40960
#define EB_ANSWER_MAGIC       "EBA1"
#define EB_ANSWER_RESULT_OFF  5
#define EB_ANSWER_VALUES_OFF  8
#define EB_ANSWER_HEAD        16
#define EB_ANSWER_LEAST       64
#define EB_ANSWER_BYTES       480

/* A clip in the answer to EB_MESSAGE_LIST. */
#define EB_ENTRY_EVENT_OFF    4
#define EB_ENTRY_LENGTH_OFF   5
#define EB_ENTRY_NAME_OFF     6

enum eb_message {
	EB_MESSAGE_ABOUT = 1,
	EB_MESSAGE_LIST = 2,
	EB_MESSAGE_REMOVE = 3,
	EB_MESSAGE_WRITE = 4,
	EB_MESSAGE_UPDATE = 5,
	EB_MESSAGE_RESTART = 6,
};

enum eb_answer {
	EB_ANSWER_OK = 0,
	EB_ANSWER_UNKNOWN = 1,  /* this firmware cannot do that */
	EB_ANSWER_WRONG = 2,    /* there cannot be such a name, or piece */
	EB_ANSWER_NO_CARD = 3,
	EB_ANSWER_NOT_FOUND = 4,
	EB_ANSWER_FULL = 5,
	EB_ANSWER_FAILED = 6,   /* the card did, or the flash */
};

#define EB_CAN_SHOW_CLIPS     1
#define EB_CAN_UPDATE         2

enum eb_update_state {
	EB_UPDATE_NONE = 0,
	EB_UPDATE_TRIAL = 1,    /* this firmware is new, and nobody has read an answer from it */
	EB_UPDATE_READY = 2,    /* a new one waits for the next restart */
};

/* Decoded extra-data block. */
struct eb_extra_data {
	uint8_t enable;
	float   joints[EB_JOINT_COUNT];
};

/* Receive buffer: one full frame plus the trailing 32-byte control block.
 * Matches the host/firmware rxData[2][60*240*3 + 32] ping-pong sizing.
 */
#define EB_RX_BUF_BYTES       (EB_STRIPE_BYTES + EB_EXTRA_BYTES) /* 43232 */

/* The device sends this many bytes (telemetry) before each chunk; the host
 * reads them before it sends the chunk, which paces the stream. */
#define EB_STATUS_BYTES       32

/* Capacity of a receive buffer: a whole number of packets, so the USB
 * controller can never write past it, whatever the host sends. */
#define EB_RX_XFER_BYTES      ((EB_CHUNK_PACKETS + 1) * EB_PACKET_SIZE) /* 43520 */

/* Pack/unpack helpers (implemented in protocol.c). */
void eb_extra_decode(const uint8_t *buf32, struct eb_extra_data *out);
void eb_extra_encode(const struct eb_extra_data *in, uint8_t *buf32);

/* Little-endian float32 helpers, also used by the servo bus. */
float eb_get_le_float(const uint8_t *p);
void eb_put_le_float(uint8_t *p, float f);

#endif /* ELECTRONBOT_PROTOCOL_H_ */
