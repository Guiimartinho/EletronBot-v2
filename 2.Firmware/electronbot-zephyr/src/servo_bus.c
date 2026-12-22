/*
 * Servo bus transactions, as Robot::TransmitAndReceiveI2cPacket in the
 * original firmware (Bsp/robot.cpp), with bounded retries.
 */
#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/drivers/i2c.h>
#include <zephyr/logging/log.h>

#include "protocol.h"
#include "servo_bus.h"
#include "watchdog.h"

LOG_MODULE_REGISTER(eb_servo, CONFIG_EB_LOG_LEVEL);

static const struct device *const bus = DEVICE_DT_GET(DT_NODELABEL(eb_servo_i2c));

/* A write and its read must not interleave with another transaction (the
 * stream, the shell and the sensors all use the bus). */
static K_MUTEX_DEFINE(bus_lock);

int eb_servo_bus_init(void)
{
	if (!device_is_ready(bus)) {
		LOG_ERR("servo I2C bus not ready");
		return -ENODEV;
	}
	return 0;
}

void eb_servo_bus_lock(void)
{
	k_mutex_lock(&bus_lock, K_FOREVER);
}

void eb_servo_bus_unlock(void)
{
	k_mutex_unlock(&bus_lock);
}

int eb_servo_transact(uint8_t addr, const uint8_t tx[EB_SERVO_MSG_LEN],
		      uint8_t rx[EB_SERVO_MSG_LEN])
{
	int ret = -EIO;

	k_mutex_lock(&bus_lock, K_FOREVER);

	for (int i = 0; i < CONFIG_EB_SERVO_WRITE_ATTEMPTS; i++) {
		/* On a stuck bus each attempt takes a while to fail: that is
		 * a robot without joints, not a stuck firmware. */
		eb_watchdog_feed();
		ret = i2c_write(bus, tx, EB_SERVO_MSG_LEN, addr);
		if (ret == 0) {
			break;
		}
	}

	if (ret == 0) {
		/* The servo prepares its answer after the write; if the read
		 * comes too early it is refused, so try again shortly. */
		for (int i = 0; i < CONFIG_EB_SERVO_READ_ATTEMPTS; i++) {
			eb_watchdog_feed();
			ret = i2c_read(bus, rx, EB_SERVO_MSG_LEN, addr);
			if (ret == 0) {
				break;
			}
			k_busy_wait(100);
		}
	}

	k_mutex_unlock(&bus_lock);

	if (ret != 0) {
		LOG_DBG("servo 0x%02x opcode 0x%02x failed (%d)", addr, tx[0], ret);
	}
	return ret;
}

int eb_servo_command(uint8_t addr, uint8_t opcode, float value, float *reply)
{
	uint8_t tx[EB_SERVO_MSG_LEN] = { opcode };
	uint8_t rx[EB_SERVO_MSG_LEN];
	int ret;

	eb_put_le_float(&tx[1], value);
	ret = eb_servo_transact(addr, tx, rx);
	if (ret == 0 && reply != NULL) {
		*reply = eb_get_le_float(&rx[1]);
	}
	return ret;
}

int eb_servo_enable(uint8_t addr, bool enable)
{
	uint8_t tx[EB_SERVO_MSG_LEN] = { EB_SERVO_OP_ENABLE, enable ? 1 : 0 };
	uint8_t rx[EB_SERVO_MSG_LEN];

	return eb_servo_transact(addr, tx, rx);
}

int eb_servo_set_id(uint8_t addr, uint8_t new_id8)
{
	uint8_t tx[EB_SERVO_MSG_LEN] = { EB_SERVO_OP_SET_ID, new_id8 };
	uint8_t rx[EB_SERVO_MSG_LEN];

	return eb_servo_transact(addr, tx, rx);
}
