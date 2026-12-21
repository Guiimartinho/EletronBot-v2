/*
 * ServoDrive firmware (Zephyr): the controller of one ElectronBot joint.
 *
 * A port of the original bare-metal firmware
 * (legacy/2.Firmware/ServoDrive-fw-ll) for a board that can run Zephyr; the
 * original STM32F042 has 6 KB of RAM and keeps the original firmware. Same
 * I2C commands and answers, same control law and settings.
 */
#include "app.h"

int main(void)
{
	return sd_app_start();
}
