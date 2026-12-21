/*
 * The joint: position feedback, the DCE and the motor, stepped at 200 Hz as
 * the original's TIM14 interrupt, and the commands the head sends
 * (I2C_SlaveDMARxCpltCallback in legacy/2.Firmware/ServoDrive-fw-ll/src/main1.cpp).
 *
 * A command is 5 bytes, [opcode, payload x4]; the answer is 5 bytes,
 * [opcode, float32 little-endian].
 */
#ifndef SERVODRIVE_SERVO_H_
#define SERVODRIVE_SERVO_H_

#include <stdbool.h>
#include <stdint.h>

#include "config.h"
#include "dce.h"

#define SD_CONTROL_HZ 200
#define SD_MSG_LEN    5

#define SD_OP_SET_ANGLE        0x01 /* answer: angle */
#define SD_OP_SET_VELOCITY     0x02 /* answer: velocity */
#define SD_OP_SET_TORQUE       0x03 /* not stored; answer: angle */
#define SD_OP_GET_ANGLE        0x11
#define SD_OP_GET_VELOCITY     0x12
#define SD_OP_SET_ID           0x21 /* payload byte 1: new 8-bit address; stored */
#define SD_OP_SET_KP           0x22 /* stored; answer: angle (also 0x23..0x27) */
#define SD_OP_SET_KI           0x23
#define SD_OP_SET_KV           0x24
#define SD_OP_SET_KD           0x25
#define SD_OP_SET_TORQUE_LIMIT 0x26
#define SD_OP_SET_INIT_POS     0x27
#define SD_OP_ENABLE           0xff /* payload byte 1: 0 or 1; answer bytes 1-4 not updated */

struct sd_servo {
	struct sd_dce dce;
	float angle;     /* degrees, from the potentiometer */
	float velocity;  /* degrees per control period */
	bool enabled;
	bool primed;     /* a first angle was read */
	uint32_t ticks;
	uint32_t pot_errors;
};

extern struct sd_servo sd_servo;

/* Controller and motor state from the settings, as the original Main(). */
void sd_servo_init(const struct sd_config *cfg);

/* One control period: read the angle, run the DCE, set the PWM. */
void sd_servo_tick(void);

/* Flags returned by sd_command(). */
#define SD_CMD_NEW_ID 0x01 /* move to sd_config.node_id once the answer is read */

/* Run one command. `reply` keeps its bytes 1-4 for the opcodes whose answer
 * the original does not update (0xff and unknown opcodes). */
int sd_command(const uint8_t cmd[SD_MSG_LEN], uint8_t reply[SD_MSG_LEN]);

#endif /* SERVODRIVE_SERVO_H_ */
