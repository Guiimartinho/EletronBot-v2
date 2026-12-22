#include <math.h>
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/drivers/emul.h>
#include <zephyr/drivers/i2c.h>
#include <zephyr/drivers/i2c_emul.h>

#include "protocol.h"
#include "servo_emul.h"

#define DT_DRV_COMPAT electronbot_servodrive_emul

#define MAX_SERVOS 8
static struct servo_emul_state *servos[MAX_SERVOS];

struct servo_emul_state *servo_emul(uint8_t addr)
{
	for (int i = 0; i < MAX_SERVOS; i++) {
		if (servos[i] != NULL && servos[i]->addr == addr) {
			return servos[i];
		}
	}
	return NULL;
}

void servo_emul_reset_counters(void)
{
	for (int i = 0; i < MAX_SERVOS; i++) {
		if (servos[i] != NULL) {
			servos[i]->writes = 0;
			servos[i]->reads = 0;
			servos[i]->set_angle_cmds = 0;
			servos[i]->enable_cmds = 0;
			servos[i]->farthest = 0.0f;
		}
	}
}

static void answer(struct servo_emul_state *s, uint8_t opcode, float value)
{
	s->tx[0] = opcode;
	eb_put_le_float(&s->tx[1], value);
}

/* Same opcodes and answers as ServoDrive-fw/UserApp/main.cpp. */
static void on_command(struct servo_emul_state *s, const uint8_t rx[5])
{
	float value = eb_get_le_float(&rx[1]);

	switch (rx[0]) {
	case 0x01:
		s->set_angle_cmds++;
		s->setpoint = value;
		if (s->enabled) {
			s->farthest = MAX(s->farthest, fabsf(value - s->angle));
		}
		if (s->enabled && !s->stuck) {
			s->angle = value;
		}
		answer(s, 0x01, s->angle);
		break;
	case 0x02:
		answer(s, 0x02, 0.0f);
		break;
	case 0x03:
		s->torque = value;
		answer(s, 0x03, s->angle);
		break;
	case 0x11:
		answer(s, 0x11, s->angle);
		break;
	case 0x12:
		answer(s, 0x12, 0.0f);
		break;
	case 0x21:
		s->node_id = rx[1];
		answer(s, 0x21, s->angle);
		break;
	case 0x22: s->kp = value; answer(s, rx[0], s->angle); break;
	case 0x23: s->ki = value; answer(s, rx[0], s->angle); break;
	case 0x24: s->kv = value; answer(s, rx[0], s->angle); break;
	case 0x25: s->kd = value; answer(s, rx[0], s->angle); break;
	case 0x26: s->torque_limit = value; answer(s, rx[0], s->angle); break;
	case 0x27: s->init_angle = value; answer(s, rx[0], s->angle); break;
	case 0xff:
		/* The answer is not refreshed: the next read returns stale bytes. */
		s->enable_cmds++;
		s->enabled = rx[1] != 0;
		if (s->enabled) {       /* off it goes, to the last set-point */
			s->farthest = MAX(s->farthest, fabsf(s->setpoint - s->angle));
			s->angle = s->stuck ? s->angle : s->setpoint;
		}
		break;
	default:
		break;
	}
}

static int servo_emul_transfer(const struct emul *target, struct i2c_msg *msgs,
			       int num_msgs, int addr)
{
	struct servo_emul_state *s = target->data;

	ARG_UNUSED(addr);
	if (s->offline) {
		return -EIO;
	}
	for (int i = 0; i < num_msgs; i++) {
		if (msgs[i].len != 5) {
			return -EIO;
		}
		if (msgs[i].flags & I2C_MSG_READ) {
			memcpy(msgs[i].buf, s->tx, 5);
			s->reads++;
		} else {
			s->writes++;
			on_command(s, msgs[i].buf);
		}
	}
	return 0;
}

static int servo_emul_init(const struct emul *target, const struct device *parent)
{
	struct servo_emul_state *s = target->data;

	ARG_UNUSED(parent);
	s->addr = target->bus.i2c->addr;
	s->node_id = s->addr << 1;
	for (int i = 0; i < MAX_SERVOS; i++) {
		if (servos[i] == NULL) {
			servos[i] = s;
			break;
		}
	}
	return 0;
}

static const struct i2c_emul_api servo_emul_api = {
	.transfer = servo_emul_transfer,
};

#define SERVO_EMUL(n)                                                             \
	static struct servo_emul_state servo_emul_data_##n;                     \
	DEVICE_DT_INST_DEFINE(n, NULL, NULL, NULL, NULL, POST_KERNEL,           \
			      CONFIG_APPLICATION_INIT_PRIORITY, NULL);          \
	EMUL_DT_INST_DEFINE(n, servo_emul_init, &servo_emul_data_##n, NULL,     \
			    &servo_emul_api, NULL);

DT_INST_FOREACH_STATUS_OKAY(SERVO_EMUL)
