/*
 * The I2C target, with Zephyr's target API. The original receives the 5-byte
 * command by DMA, prepares the 5-byte answer, sends it on the next read and
 * then takes its new address if the command was 0x21. The same here:
 *
 *   write of 5 bytes  -> sd_command() runs at the fifth byte
 *   read              -> the answer (bytes past the fifth read as 0)
 *   STOP after a read -> a new address, if one is pending
 *
 * A write shorter than 5 bytes is dropped at STOP; a sixth byte is refused.
 */
#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/drivers/i2c.h>
#include <zephyr/logging/log.h>

#include "config.h"
#include "i2c_target.h"
#include "servo.h"

LOG_MODULE_REGISTER(sd_i2c, LOG_LEVEL_INF);

#define SERVO_NODE DT_COMPAT_GET_ANY_STATUS_OKAY(electronbot_servodrive)

static const struct device *const bus = DEVICE_DT_GET(DT_PHANDLE(SERVO_NODE, i2c_bus));

static uint8_t rx[SD_MSG_LEN];
static uint8_t rx_len;
static uint8_t reply[SD_MSG_LEN];
static uint8_t tx_pos;
static bool reading;
static bool new_id_pending;

static struct i2c_target_config target;

static void readdress(struct k_work *work)
{
	int ret;

	ARG_UNUSED(work);
	(void)i2c_target_unregister(bus, &target);
	target.address = sd_config.node_id >> 1;
	ret = i2c_target_register(bus, &target);
	if (ret != 0) {
		LOG_ERR("cannot answer at 0x%02x (%d)", target.address, ret);
		return;
	}
	LOG_INF("now at address 0x%02x", target.address);
}

static K_WORK_DEFINE(readdress_work, readdress);

static int write_requested(struct i2c_target_config *cfg)
{
	ARG_UNUSED(cfg);
	rx_len = 0;
	reading = false;
	return 0;
}

static int write_received(struct i2c_target_config *cfg, uint8_t val)
{
	ARG_UNUSED(cfg);
	if (rx_len >= SD_MSG_LEN) {
		return -EIO;
	}
	rx[rx_len++] = val;
	if (rx_len == SD_MSG_LEN && (sd_command(rx, reply) & SD_CMD_NEW_ID)) {
		new_id_pending = true;
	}
	return 0;
}

static int read_requested(struct i2c_target_config *cfg, uint8_t *val)
{
	ARG_UNUSED(cfg);
	reading = true;
	tx_pos = 0;
	*val = reply[tx_pos++];
	return 0;
}

static int read_processed(struct i2c_target_config *cfg, uint8_t *val)
{
	ARG_UNUSED(cfg);
	*val = tx_pos < SD_MSG_LEN ? reply[tx_pos++] : 0;
	return 0;
}

static int stop(struct i2c_target_config *cfg)
{
	ARG_UNUSED(cfg);
	if (reading && new_id_pending) {
		new_id_pending = false;
		k_work_submit(&readdress_work);
	}
	reading = false;
	rx_len = 0;
	return 0;
}

static const struct i2c_target_callbacks callbacks = {
	.write_requested = write_requested,
	.write_received = write_received,
	.read_requested = read_requested,
	.read_processed = read_processed,
	.stop = stop,
};

int sd_i2c_target_start(uint8_t node_id)
{
	if (!device_is_ready(bus)) {
		LOG_ERR("I2C bus not ready");
		return -ENODEV;
	}
	target.address = node_id >> 1;
	target.callbacks = &callbacks;
	return i2c_target_register(bus, &target);
}

uint8_t sd_i2c_target_address(void)
{
	return target.address;
}
