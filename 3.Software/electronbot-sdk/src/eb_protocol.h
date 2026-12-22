/*
 * The ElectronBot wire protocol, host side: how one frame goes to the robot.
 *
 * Plain C with no OS calls. The firmware's tests run this same code as their
 * USB host (2.Firmware/electronbot-zephyr/tests/stream), so the SDK and the
 * firmware are checked against each other.
 *
 * A frame is 240 x 240 x 3 = 172800 bytes, sent in 4 chunks of 60 rows
 * (43200 bytes). For each chunk the host:
 *   1. reads 32 status bytes on the bulk IN endpoint (0x81): the robot is
 *      ready for the chunk, and the bytes carry the measured joint angles;
 *   2. writes the chunk's first 43008 bytes (84 x 512) on bulk OUT (0x01);
 *   3. writes a 224-byte tail: the chunk's last 192 bytes, then the 32-byte
 *      extra block (enable flag and joint set-points).
 * The tail ends its transfer with a short packet, which is how the robot
 * finds the end of each chunk.
 *
 * The 32-byte blocks (status and extra): byte 0 is the enable flag (0 in
 * the status), bytes 1 to 24 six little-endian float32 joint angles in
 * degrees. The original leaves bytes 25 to 31 at 0; this project's firmware
 * uses them when byte 25 is EB_EXTRA_MARK (src/protocol.h there).
 */
#ifndef EB_PROTOCOL_H_
#define EB_PROTOCOL_H_

#include <stddef.h>
#include <stdint.h>

#include "electronbot.h"

#ifdef __cplusplus
extern "C" {
#endif

#define EB_EP_OUT             0x01
#define EB_EP_IN              0x81

#define EB_CHUNKS             4
#define EB_CHUNK_IMAGE_BYTES  (EB_FRAME_BYTES / EB_CHUNKS)  /* 43200 */
#define EB_CHUNK_BODY_BYTES   (84 * 512)                    /* 43008 */
#define EB_TAIL_IMAGE_BYTES   (EB_CHUNK_IMAGE_BYTES - EB_CHUNK_BODY_BYTES) /* 192 */
#define EB_TAIL_BYTES         (EB_TAIL_IMAGE_BYTES + EB_EXTRA_BYTES)       /* 224 */
#define EB_STATUS_BYTES       32

#define EB_EXTRA_MARK         0xEB
#define EB_EXTRA_MARK_AT      25
#define EB_EXTRA_HOLD_AT      26   /* to the robot: tenths of a second */
#define EB_STATUS_FLAGS_AT    26   /* from it: a bit per blocked joint, and two more */
#define EB_STATUS_MISSING_AT  27   /* from it: a bit per servo that does not answer, */
#define EB_STATUS_JOINTS      0x3F
#define EB_STATUS_PARKED      0x40
#define EB_STATUS_HELD        0x80 /* somebody has it in their hands */
#define EB_STATUS_NO_GESTURES 0x40 /* and per sensor that does not */
#define EB_STATUS_NO_MOTION   0x80
#define EB_STATUS_EVENT_AT    28   /* from it: enum eb_event, and a count in bits 4 to 7 */
#define EB_STATUS_ACCEL_AT    29   /* from it: 3 x int8, in 1/64 g */

/* A status read asks for a whole high-speed packet, so a longer packet
 * cannot overflow the buffer; the robot sends 32 bytes. */
#define EB_STATUS_READ_BYTES  512

/*
 * Between two frames a program may also ask something of this project's
 * firmware: a message and its answer (src/protocol.h there describes them).
 * The original firmware does not know messages; bcdDevice tells.
 */
#define EB_RELEASE_MESSAGES   0x0310
#define EB_MESSAGE_HEAD       80
#define EB_MESSAGE_NAME       56    /* bytes of a name, with its end */
#define EB_MESSAGE_DATA       40960
#define EB_ANSWER_HEAD        16
#define EB_ANSWER_LEAST       64
#define EB_ANSWER_MOST        480

enum eb_message_kind {
	EB_MESSAGE_ABOUT = 1,
	EB_MESSAGE_LIST = 2,
	EB_MESSAGE_REMOVE = 3,
	EB_MESSAGE_WRITE = 4,
	EB_MESSAGE_UPDATE = 5,
	EB_MESSAGE_RESTART = 6,
};

/* In the answer to ABOUT: value 2 (among others), and value 6. */
#define EB_CAN_UPDATE         2

enum eb_update_state {
	EB_UPDATE_NONE = 0,
	EB_UPDATE_TRIAL = 1,     /* its firmware is new, and nobody has read an answer from it */
	EB_UPDATE_READY = 2,     /* a new one waits for the next restart */
};

enum eb_answer_result {
	EB_ANSWER_OK = 0,
	EB_ANSWER_UNKNOWN = 1,
	EB_ANSWER_WRONG = 2,
	EB_ANSWER_NO_CARD = 3,
	EB_ANSWER_NOT_FOUND = 4,
	EB_ANSWER_FULL = 5,
	EB_ANSWER_FAILED = 6,
};

struct eb_message {
	int what;                /* enum eb_message_kind */
	uint32_t offset, total;
	const char *name;        /* or NULL */
	const uint8_t *data;     /* `size` bytes, EB_MESSAGE_DATA at most */
	size_t size;
};

struct eb_answer {
	int result;              /* enum eb_answer_result */
	size_t len;
	uint8_t bytes[EB_STATUS_READ_BYTES];   /* all of it, from "EBA1" on */
};

/*
 * How the protocol reaches the robot. Each call returns EB_OK or an
 * EB_ERR_* code; EB_ERR_TIMEOUT when nothing came within `timeout_ms`.
 *   read   one bulk IN transfer on 0x81 of at most `size` bytes; `got` is
 *          how many arrived
 *   write  one bulk OUT transfer on 0x01 of all `len` bytes
 *   close  release the robot; `ctx` is not used after
 *   reopen after the robot restarted: find it again, and its new `release`.
 *          An error: it is not back yet. NULL: this transport cannot
 * `release` is the robot's bcdDevice, 0 if there is none.
 */
struct eb_transport {
	const char *name;
	int (*read)(void *ctx, uint8_t *buf, size_t size, size_t *got, unsigned int timeout_ms);
	int (*write)(void *ctx, const uint8_t *data, size_t len, unsigned int timeout_ms);
	void (*close)(void *ctx);
	void *ctx;
	unsigned int release;
	int (*reopen)(void *ctx, unsigned int *release);
};

struct eb_timing {
	unsigned int status_timeout_ms;  /* one status read */
	unsigned int status_attempts;    /* reads before giving up on a status */
	unsigned int write_timeout_ms;   /* one write */
	unsigned int answer_timeout_ms;  /* one read of an answer */
	unsigned int answer_attempts;
	unsigned int restart_look_ms;    /* between two looks for a robot that restarts */
	unsigned int restart_limit_ms;   /* until it has to be back */
};

/* The original SDK read the status with 100 ms timeouts, forever; here it
 * gives up after 2 s, so a robot that went quiet does not hang the program.
 * An answer may have to wait for a slow card, or for the robot's flash. A robot
 * that restarts with a new firmware takes 20 s or so; if that one does not
 * work, it is back with the old one in about 3 minutes. */
#define EB_TIMING_DEFAULT { 100, 20, 1000, 1000, 10, 300, 240000 }

/* Send chunk `chunk` (0 to 3) of `frame` with `extra`. `status` gets the
 * status block read before it. */
int eb_protocol_send_chunk(const struct eb_transport *t, const uint8_t *frame, int chunk,
			   const uint8_t extra[EB_EXTRA_BYTES], uint8_t status[EB_STATUS_BYTES],
			   const struct eb_timing *timing);

/* Send a whole frame; `status` gets the last of its four status blocks. */
int eb_protocol_send_frame(const struct eb_transport *t, const uint8_t *frame,
			   const uint8_t extra[EB_EXTRA_BYTES], uint8_t status[EB_STATUS_BYTES],
			   const struct eb_timing *timing);

/* Send a message, for a robot whose `release` is EB_RELEASE_MESSAGES or later,
 * and get its answer, which has the same `number`. */
int eb_protocol_ask(const struct eb_transport *t, const struct eb_message *message, uint16_t number,
		    struct eb_answer *answer, const struct eb_timing *timing);

/* The little-endian numbers of messages and answers. */
uint32_t eb_get_le32(const uint8_t *p);
void eb_put_le32(uint8_t *p, uint32_t value);

/* Value 1, 2... of an answer; 0 if it has not that many. */
uint32_t eb_answer_value(const struct eb_answer *answer, int which);

/* Write the enable flag and six angles to an extra block (bytes 0 to 24). */
void eb_extra_pack(uint8_t extra[EB_EXTRA_BYTES], const float joints[EB_JOINT_COUNT], int enable);

/* The six angles of a status or extra block. */
void eb_extra_unpack(const uint8_t block[EB_EXTRA_BYTES], float joints[EB_JOINT_COUNT]);

#ifdef __cplusplus
}
#endif

#endif /* EB_PROTOCOL_H_ */
