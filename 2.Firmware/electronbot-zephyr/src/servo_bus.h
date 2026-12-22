/*
 * Servo bus: the head talks to the six ServoDrive boards over I2C1.
 *
 * Protocol of the original ServoDrive firmware: every transaction is a 5-byte
 * write [opcode, payload x4] followed by a separate 5-byte read
 * [opcode echo, float32 little-endian]. The original head firmware retried
 * each half forever, so one missing servo froze the whole robot; here the
 * attempts are bounded (Kconfig) and the caller gets an error instead.
 */
#ifndef ELECTRONBOT_SERVO_BUS_H_
#define ELECTRONBOT_SERVO_BUS_H_

#include <stdbool.h>
#include <stdint.h>

#define EB_SERVO_MSG_LEN              5

#define EB_SERVO_OP_SET_ANGLE         0x01 /* set-point, degrees */
#define EB_SERVO_OP_SET_VELOCITY      0x02
#define EB_SERVO_OP_SET_TORQUE        0x03
#define EB_SERVO_OP_GET_ANGLE         0x11
#define EB_SERVO_OP_GET_VELOCITY      0x12
#define EB_SERVO_OP_SET_ID            0x21 /* payload byte 1: new 8-bit address */
#define EB_SERVO_OP_SET_KP            0x22
#define EB_SERVO_OP_SET_KI            0x23
#define EB_SERVO_OP_SET_KV            0x24
#define EB_SERVO_OP_SET_KD            0x25
#define EB_SERVO_OP_SET_TORQUE_LIMIT  0x26
#define EB_SERVO_OP_SET_INIT_ANGLE    0x27
#define EB_SERVO_OP_ENABLE            0xff /* payload byte 1: 0 or 1 */

int eb_servo_bus_init(void);

/* The bus for who else uses it (sensors.c), between two servo transactions. */
void eb_servo_bus_lock(void);
void eb_servo_bus_unlock(void);

/* One write + read pair; `addr` is the 7-bit address (the original's 8-bit
 * id >> 1). Returns 0 or the I2C error of the last attempt. */
int eb_servo_transact(uint8_t addr, const uint8_t tx[EB_SERVO_MSG_LEN],
		      uint8_t rx[EB_SERVO_MSG_LEN]);

/* Opcode with a float payload; the servo's float reply goes to `reply`
 * when it is not NULL. */
int eb_servo_command(uint8_t addr, uint8_t opcode, float value, float *reply);

/* Motor on/off. The servo answers with stale bytes, which are ignored. */
int eb_servo_enable(uint8_t addr, bool enable);

/* Give a servo a new address (8-bit form, as the original), stored in its
 * flash. It answers this command at the old address, then at the new one. */
int eb_servo_set_id(uint8_t addr, uint8_t new_id8);

#endif /* ELECTRONBOT_SERVO_BUS_H_ */
