/*
 * GC9A01 driver for the stream (the panel is driven here, not by Zephyr's
 * display driver, so the host's frames go to the panel as they arrive).
 *
 * The panel node (compatible "electronbot,gc9a01-panel") gives the SPI bus
 * and the DC, reset, chip-select and backlight lines.
 */
#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/drivers/spi.h>
#include <zephyr/logging/log.h>

#include "display.h"

LOG_MODULE_REGISTER(eb_display, CONFIG_EB_LOG_LEVEL);

#define PANEL DT_COMPAT_GET_ANY_STATUS_OKAY(electronbot_gc9a01_panel)

static const struct spi_dt_spec spi = SPI_DT_SPEC_GET(PANEL,
	SPI_OP_MODE_CONTROLLER | SPI_WORD_SET(8) | SPI_TRANSFER_MSB);
static const struct gpio_dt_spec dc = GPIO_DT_SPEC_GET(PANEL, dc_gpios);
static const struct gpio_dt_spec rst = GPIO_DT_SPEC_GET(PANEL, reset_gpios);
static const struct gpio_dt_spec cs = GPIO_DT_SPEC_GET(PANEL, chip_select_gpios);
static const struct gpio_dt_spec bl = GPIO_DT_SPEC_GET(PANEL, backlight_gpios);

/*
 * Init sequence of the original firmware (Screen::Init, orientation
 * DEGREE_0, colour mode BIT_18), in order. A test compares this table with
 * legacy/2.Firmware/ElectronBot-fw/Bsp/screen.cpp.
 */
struct gc9a01_cmd {
	uint8_t cmd;
	uint8_t len;
	uint8_t data[12];
	uint8_t delay_ms;
};

static const struct gc9a01_cmd gc9a01_init_seq[] = {
	{ 0xEF, 0 },
	{ 0xEB, 1, { 0x14 } },
	{ 0xFE, 0 },
	{ 0xEF, 0 },
	{ 0xEB, 1, { 0x14 } },
	{ 0x84, 1, { 0x40 } },
	{ 0x85, 1, { 0xFF } },
	{ 0x86, 1, { 0xFF } },
	{ 0x87, 1, { 0xFF } },
	{ 0x88, 1, { 0x0A } },
	{ 0x89, 1, { 0x21 } },
	{ 0x8A, 1, { 0x00 } },
	{ 0x8B, 1, { 0x80 } },
	{ 0x8C, 1, { 0x01 } },
	{ 0x8D, 1, { 0x01 } },
	{ 0x8E, 1, { 0xFF } },
	{ 0x8F, 1, { 0xFF } },
	{ 0xB6, 2, { 0x00, 0x00 } },
	{ 0x36, 1, { 0x18 } }, /* MADCTL, DEGREE_0 */
	{ 0x3A, 1, { 0x06 } }, /* COLMOD, 18 bits per pixel */
	{ 0x90, 4, { 0x08, 0x08, 0x08, 0x08 } },
	{ 0xBD, 1, { 0x06 } },
	{ 0xBC, 1, { 0x00 } },
	{ 0xFF, 3, { 0x60, 0x01, 0x04 } },
	{ 0xC3, 1, { 0x13 } },
	{ 0xC4, 1, { 0x13 } },
	{ 0xC9, 1, { 0x22 } },
	{ 0xBE, 1, { 0x11 } },
	{ 0xE1, 2, { 0x10, 0x0E } },
	{ 0xDF, 3, { 0x21, 0x0C, 0x02 } },
	{ 0xF0, 6, { 0x45, 0x09, 0x08, 0x08, 0x26, 0x2A } },
	{ 0xF1, 6, { 0x43, 0x70, 0x72, 0x36, 0x37, 0x6F } },
	{ 0xF2, 6, { 0x45, 0x09, 0x08, 0x08, 0x26, 0x2A } },
	{ 0xF3, 6, { 0x43, 0x70, 0x72, 0x36, 0x37, 0x6F } },
	{ 0xED, 2, { 0x1B, 0x0B } },
	{ 0xAE, 1, { 0x77 } },
	{ 0xCD, 1, { 0x63 } },
	{ 0x70, 9, { 0x07, 0x07, 0x04, 0x0E, 0x0F, 0x09, 0x07, 0x08, 0x03 } },
	{ 0xE8, 1, { 0x34 } },
	{ 0x62, 12, { 0x18, 0x0D, 0x71, 0xED, 0x70, 0x70,
		      0x18, 0x0F, 0x71, 0xEF, 0x70, 0x70 } },
	{ 0x63, 12, { 0x18, 0x11, 0x71, 0xF1, 0x70, 0x70,
		      0x18, 0x13, 0x71, 0xF3, 0x70, 0x70 } },
	{ 0x64, 7, { 0x28, 0x29, 0xF1, 0x01, 0xF1, 0x00, 0x07 } },
	{ 0x66, 10, { 0x3C, 0x00, 0xCD, 0x67, 0x45, 0x45, 0x10, 0x00, 0x00, 0x00 } },
	{ 0x67, 10, { 0x00, 0x3C, 0x00, 0x00, 0x00, 0x01, 0x54, 0x10, 0x32, 0x98 } },
	{ 0x74, 7, { 0x10, 0x85, 0x80, 0x00, 0x00, 0x4E, 0x00 } },
	{ 0x98, 2, { 0x3E, 0x07 } },
	{ 0x35, 0 },               /* tearing effect line on */
	{ 0x21, 0 },               /* display inversion on */
	{ 0x11, 0, { 0 }, 120 },   /* sleep out */
	{ 0x29, 0, { 0 }, 20 },    /* display on */
};

static struct k_sem write_done;
static volatile bool busy;

static int spi_send(const uint8_t *data, size_t len)
{
	const struct spi_buf buf = { .buf = (void *)data, .len = len };
	const struct spi_buf_set set = { .buffers = &buf, .count = 1 };

	return spi_write_dt(&spi, &set);
}

static int write_cmd(uint8_t cmd, const uint8_t *data, size_t len)
{
	int ret;

	gpio_pin_set_dt(&dc, 0);
	ret = spi_send(&cmd, 1);
	if (ret == 0 && len > 0) {
		gpio_pin_set_dt(&dc, 1);
		ret = spi_send(data, len);
	}
	return ret;
}

int eb_display_init(void)
{
	int ret;

	k_sem_init(&write_done, 0, 1);

	if (!spi_is_ready_dt(&spi) || !gpio_is_ready_dt(&dc) || !gpio_is_ready_dt(&rst) ||
	    !gpio_is_ready_dt(&cs) || !gpio_is_ready_dt(&bl)) {
		LOG_ERR("LCD bus or lines not ready");
		return -ENODEV;
	}

	/* Command mode, panel in reset, backlight off; the original selects
	 * the panel once here and never releases it. */
	gpio_pin_configure_dt(&dc, GPIO_OUTPUT_INACTIVE);
	gpio_pin_configure_dt(&rst, GPIO_OUTPUT_ACTIVE);
	gpio_pin_configure_dt(&bl, GPIO_OUTPUT_INACTIVE);
	gpio_pin_configure_dt(&cs, GPIO_OUTPUT_ACTIVE);

	k_msleep(5);
	gpio_pin_set_dt(&rst, 1);
	k_msleep(10);
	gpio_pin_set_dt(&rst, 0);
	k_msleep(120);

	for (size_t i = 0; i < ARRAY_SIZE(gc9a01_init_seq); i++) {
		const struct gc9a01_cmd *c = &gc9a01_init_seq[i];

		ret = write_cmd(c->cmd, c->data, c->len);
		if (ret != 0) {
			LOG_ERR("init command 0x%02x failed (%d)", c->cmd, ret);
			return ret;
		}
		if (c->delay_ms != 0) {
			k_msleep(c->delay_ms);
		}
	}

	eb_display_backlight(true);
	LOG_INF("GC9A01 ready");
	return 0;
}

int eb_display_set_window(uint16_t x0, uint16_t x1, uint16_t y0, uint16_t y1)
{
	const uint8_t col[] = { x0 >> 8, x0 & 0xff, x1 >> 8, x1 & 0xff };
	const uint8_t row[] = { y0 >> 8, y0 & 0xff, y1 >> 8, y1 & 0xff };
	int ret;

	ret = write_cmd(0x2A, col, sizeof(col));
	if (ret == 0) {
		ret = write_cmd(0x2B, row, sizeof(row));
	}
	return ret;
}

static void write_complete(const struct device *dev, int result, void *data)
{
	ARG_UNUSED(dev);
	ARG_UNUSED(data);

	if (result != 0) {
		LOG_ERR("LCD transfer failed (%d)", result);
	}
	busy = false;
	k_sem_give(&write_done);
}

int eb_display_write(const uint8_t *data, size_t len, bool append)
{
	/* Kept static: the transfer may outlive this call. */
	static struct spi_buf buf;
	static struct spi_buf_set set = { .buffers = &buf, .count = 1 };
	int ret;

	ret = write_cmd(append ? 0x3C : 0x2C, NULL, 0);
	if (ret != 0) {
		return ret;
	}

	gpio_pin_set_dt(&dc, 1);
	buf.buf = (void *)data;
	buf.len = len;
	k_sem_reset(&write_done);
	busy = true;

#ifdef CONFIG_SPI_ASYNC
	/* spi_transceive_cb() does not check that the driver has it. */
	if (DEVICE_API_GET(spi, spi.bus)->transceive_async != NULL) {
		ret = spi_transceive_cb(spi.bus, &spi.config, &set, NULL, write_complete, NULL);
		if (ret != 0) {
			busy = false;
		}
		return ret;
	}
#endif
	/* No background transfer on this bus (the emulator in tests). */
	ret = spi_write_dt(&spi, &set);
	write_complete(spi.bus, ret, NULL);
	return ret;
}

int eb_display_wait(k_timeout_t timeout)
{
	if (!busy) {
		return 0;
	}
	if (k_sem_take(&write_done, timeout) != 0) {
		busy = false;
		return -ETIMEDOUT;
	}
	return 0;
}

bool eb_display_busy(void)
{
	return busy;
}

void eb_display_backlight(bool on)
{
	gpio_pin_set_dt(&bl, on ? 1 : 0);
}
