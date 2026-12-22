/*
 * Emulated ServoDrive boards on the emulated I2C bus, answering the
 * original ServoDrive firmware's protocol: a 5-byte command, then a 5-byte
 * answer [opcode, float32]. The motor is ideal: when enabled, it reaches the
 * set-point at once, unless something holds the joint.
 */
#ifndef SERVO_EMUL_H_
#define SERVO_EMUL_H_

#include <stdbool.h>
#include <stdint.h>

struct servo_emul_state {
	uint8_t addr;           /* 7-bit */
	bool offline;           /* refuse every transfer */
	bool stuck;             /* the joint does not move */
	bool enabled;
	float farthest;         /* the longest way a set-point sent the motor */
	float angle;            /* mechanical angle, degrees */
	float setpoint;
	uint8_t node_id;        /* set with 0x21, 8-bit form */
	float kp, ki, kv, kd, torque_limit, init_angle, torque;
	uint8_t tx[5];          /* answer to the next read */
	uint32_t writes, reads;
	uint32_t set_angle_cmds, enable_cmds;
};

struct servo_emul_state *servo_emul(uint8_t addr);
void servo_emul_reset_counters(void);

#endif /* SERVO_EMUL_H_ */
