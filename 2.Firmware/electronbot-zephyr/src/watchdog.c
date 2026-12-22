#include <zephyr/kernel.h>
#include <zephyr/devicetree.h>
#include <zephyr/drivers/watchdog.h>
#include <zephyr/logging/log.h>

#include "watchdog.h"

#if DT_NODE_HAS_STATUS_OKAY(DT_ALIAS(watchdog0)) && CONFIG_EB_WATCHDOG_MS > 0

LOG_MODULE_REGISTER(eb_watchdog, CONFIG_EB_LOG_LEVEL);

static const struct device *const wdt = DEVICE_DT_GET(DT_ALIAS(watchdog0));
static int channel = -1;
static volatile bool starving;

void eb_watchdog_start(void)
{
	const struct wdt_timeout_cfg timeout = {
		.window = { .min = 0, .max = CONFIG_EB_WATCHDOG_MS },
		.flags = WDT_FLAG_RESET_SOC,
	};
	int ret;

	if (!device_is_ready(wdt)) {
		LOG_ERR("watchdog not ready");
		return;
	}
	ret = wdt_install_timeout(wdt, &timeout);
	if (ret >= 0) {
		channel = ret;
		ret = wdt_setup(wdt, WDT_OPT_PAUSE_HALTED_BY_DBG);
	}
	if (ret < 0) {
		channel = -1;
		LOG_ERR("cannot start the watchdog (%d)", ret);
	}
}

void eb_watchdog_feed(void)
{
	/* Before eb_watchdog_start() too: the bootloader leaves it running. */
	if (!starving) {
		(void)wdt_feed(wdt, MAX(channel, 0));
	}
}

bool eb_watchdog_starve(void)
{
	starving = true;
	return channel >= 0;
}

#else

void eb_watchdog_start(void)
{
}

void eb_watchdog_feed(void)
{
}

bool eb_watchdog_starve(void)
{
	return false;
}

#endif
