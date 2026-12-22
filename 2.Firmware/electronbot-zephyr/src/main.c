/*
 * ElectronBot head firmware (Zephyr port of legacy/2.Firmware/ElectronBot-fw).
 *
 * Boot order of the original: USB first (the device enumerates at power-up),
 * then a 2 s pause, the LCD, the address window and the joints at angle 0,
 * then the stream loop.
 */
#include <zephyr/app_version.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>

#include "card.h"
#include "display.h"
#include "messages.h"
#include "protocol.h"
#include "robot.h"
#include "sensors.h"
#include "servo_bus.h"
#include "stream.h"
#include "update.h"
#include "usb_link.h"
#include "watchdog.h"

LOG_MODULE_REGISTER(eb_main, CONFIG_EB_LOG_LEVEL);

/* What an update says that it is, and what it then says of itself. */
BUILD_ASSERT(EB_FIRMWARE_VERSION == APP_VERSION_NUMBER);

static struct eb_robot robot;

int main(void)
{
	LOG_INF("ElectronBot head firmware " APP_VERSION_STRING);
	eb_update_start();

	(void)eb_link_init();

	k_msleep(CONFIG_EB_BOOT_DELAY_MS);

	if (eb_display_init() == 0) {
		(void)eb_display_set_window(0, EB_LCD_W - 1, 0, EB_LCD_H - 1);
	}
	(void)eb_servo_bus_init();
	eb_robot_init(&robot);
	eb_sensors_start();
	eb_card_start();
	eb_messages_start();

	eb_watchdog_start();
	eb_stream_run(&robot);
	return 0;
}
