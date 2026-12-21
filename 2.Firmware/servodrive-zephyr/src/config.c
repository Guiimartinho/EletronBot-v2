/*
 * The settings in flash. The original stores them from its main loop when an
 * I2C command marks them changed; here a work item does it.
 */
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/settings/settings.h>

#include "config.h"

LOG_MODULE_REGISTER(sd_config, LOG_LEVEL_INF);

#define SD_CONFIG_KEY "servodrive/config"

const struct sd_config sd_config_defaults = {
	.node_id = 12, /* 7-bit address 0x06: the body joint */
	.init_pos = 90.0f,
	.torque_limit = 0.5f,
	.velocity_limit = 0.0f,
	.adc_at_angle_min = 250,
	.adc_at_angle_max = 3000,
	.angle_min = 0.0f,
	.angle_max = 180.0f,
	.kp = 10.0f,
	.kv = 0.0f,
	.ki = 0.0f,
	.kd = 50.0f,
	.enable_on_boot = false,
};

struct sd_config sd_config;

static bool found;
static struct k_spinlock lock;

static int config_set(const char *name, size_t len, settings_read_cb read_cb, void *cb_arg)
{
	struct sd_config stored;
	ssize_t n;

	if (!settings_name_steq(name, "config", NULL)) {
		return -ENOENT;
	}
	if (len != sizeof(stored)) {
		/* Written by a firmware with another layout: keep the defaults. */
		LOG_WRN("stored settings have %u bytes, expected %u", (unsigned int)len,
			(unsigned int)sizeof(stored));
		return 0;
	}
	n = read_cb(cb_arg, &stored, sizeof(stored));
	if (n != sizeof(stored)) {
		return n < 0 ? (int)n : -EIO;
	}
	sd_config = stored;
	found = true;
	return 0;
}

SETTINGS_STATIC_HANDLER_DEFINE(servodrive, "servodrive", NULL, config_set, NULL, NULL);

int sd_config_load(void)
{
	int ret;

	sd_config = sd_config_defaults;
	found = false;

	ret = settings_subsys_init();
	if (ret == 0) {
		ret = settings_load_subtree("servodrive");
	}
	if (ret == 0 && !found) {
		LOG_INF("no stored settings: defaults");
		ret = settings_save_one(SD_CONFIG_KEY, &sd_config, sizeof(sd_config));
	}
	return ret;
}

static void save(struct k_work *work)
{
	struct sd_config copy;
	k_spinlock_key_t key = k_spin_lock(&lock);
	int ret;

	ARG_UNUSED(work);
	copy = sd_config;
	k_spin_unlock(&lock, key);

	ret = settings_save_one(SD_CONFIG_KEY, &copy, sizeof(copy));
	if (ret != 0) {
		LOG_ERR("storing the settings failed (%d)", ret);
	}
}

static K_WORK_DEFINE(save_work, save);

void sd_config_commit(void)
{
	k_work_submit(&save_work);
}

void sd_config_flush(void)
{
	struct k_work_sync sync;

	(void)k_work_flush(&save_work, &sync);
}
