#include <string.h>

#include <zephyr/device.h>
#include <zephyr/drivers/emul.h>
#include <zephyr/drivers/i2c.h>
#include <zephyr/drivers/i2c_emul.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/byteorder.h>

#include "chips.h"

struct chips chips;

/* ------------------------------------------------------------- MPU6050 */

#define ACCEL_CONFIG  0x1c
#define GYRO_CONFIG   0x1b
#define DATA          0x3b
#define POWER         0x6b
#define ASLEEP        0x40
#define WHO_AM_I      0x75

static void measure(void)
{
	float accel[3], rate[3];
	float g = 16384 >> ((chips.imu[ACCEL_CONFIG] >> 3) & 3);
	float dps = 131.0f / (1 << ((chips.imu[GYRO_CONFIG] >> 3) & 3));
	int16_t raw[7] = { 0 };

	world_next(&chips.world, accel, rate);
	/* The chip's axes: X to the robot's right, Y down, Z forwards. */
	raw[0] = CLAMP(-accel[1] * g, INT16_MIN, INT16_MAX);
	raw[1] = CLAMP(-accel[2] * g, INT16_MIN, INT16_MAX);
	raw[2] = CLAMP(accel[0] * g, INT16_MIN, INT16_MAX);
	raw[4] = CLAMP(-rate[1] * dps, INT16_MIN, INT16_MAX);
	raw[5] = CLAMP(-rate[2] * dps, INT16_MIN, INT16_MAX);
	raw[6] = CLAMP(rate[0] * dps, INT16_MIN, INT16_MAX);
	if ((chips.imu[POWER] & ASLEEP) != 0 || chips.lost_power) {
		memset(raw, 0, sizeof(raw));
	}
	for (int i = 0; i < 7; i++) {
		sys_put_be16(raw[i], &chips.imu[DATA + 2 * i]);
	}
	chips.readings++;
}

static int imu_transfer(const struct emul *target, struct i2c_msg *msgs, int num_msgs, int addr)
{
	static uint8_t at;

	ARG_UNUSED(target);
	ARG_UNUSED(addr);
	if (chips.no_motion) {
		return -EIO;
	}
	for (int m = 0; m < num_msgs; m++) {
		for (uint32_t i = 0; i < msgs[m].len; i++) {
			if ((msgs[m].flags & I2C_MSG_READ) != 0) {
				if (at == DATA && i == 0) {
					measure();
				}
				msgs[m].buf[i] = chips.imu[at++ & 0x7f];
			} else if (i == 0) {
				at = msgs[m].buf[0];
			} else {
				chips.imu[at++ & 0x7f] = msgs[m].buf[i];
			}
		}
	}
	return 0;
}

static int imu_init(const struct emul *target, const struct device *parent)
{
	ARG_UNUSED(target);
	ARG_UNUSED(parent);
	chips.imu[WHO_AM_I] = 0x68;
	chips.imu[POWER] = ASLEEP;      /* as after power-up */
	chips.no_motion = IS_ENABLED(CONFIG_TEST_NO_SENSORS);
	chips.no_gestures = IS_ENABLED(CONFIG_TEST_NO_SENSORS);
	world_init(&chips.world, 1);
	return 0;
}

static const struct i2c_emul_api imu_api = { .transfer = imu_transfer };

EMUL_DT_DEFINE(DT_NODELABEL(imu), imu_init, NULL, NULL, &imu_api, NULL);

/* ----------------------------------------------------------- PAJ7620U2 */

#define BANK    0xef
#define FLAGS   0x43

static int paj_transfer(const struct emul *target, struct i2c_msg *msgs, int num_msgs, int addr)
{
	static uint8_t at, bank;

	ARG_UNUSED(target);
	ARG_UNUSED(addr);
	if (chips.no_gestures) {
		return -EIO;
	}
	if (!chips.paj_awake) {         /* it wakes up, and answers the next one */
		chips.paj_awake = true;
		return -EIO;
	}
	for (int m = 0; m < num_msgs; m++) {
		for (uint32_t i = 0; i < msgs[m].len; i++) {
			if ((msgs[m].flags & I2C_MSG_READ) == 0) {
				if (i == 0) {
					at = msgs[m].buf[0];
				} else if (at == BANK) {
					bank = msgs[m].buf[i] & 1;
				} else {
					chips.paj[bank][at++] = msgs[m].buf[i];
				}
				continue;
			}
			if (bank == 0 && (at == FLAGS || at == FLAGS + 1)) {
				/* Reading them clears them. */
				msgs[m].buf[i] = at == FLAGS ? chips.hand & 0xff : chips.hand >> 8;
				chips.hand &= at == FLAGS ? 0xff00 : 0x00ff;
			} else {
				msgs[m].buf[i] = chips.paj[bank][at];
			}
			at++;
		}
	}
	return 0;
}

static int paj_init(const struct emul *target, const struct device *parent)
{
	ARG_UNUSED(target);
	ARG_UNUSED(parent);
	chips.paj[0][0x00] = 0x20;      /* its name */
	chips.paj[0][0x01] = 0x76;
	return 0;
}

static const struct i2c_emul_api paj_api = { .transfer = paj_transfer };

EMUL_DT_DEFINE(DT_NODELABEL(gesture), paj_init, NULL, NULL, &paj_api, NULL);
