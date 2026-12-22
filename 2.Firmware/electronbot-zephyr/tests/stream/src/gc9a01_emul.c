#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/drivers/emul.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/drivers/gpio/gpio_emul.h>
#include <zephyr/drivers/spi.h>
#include <zephyr/drivers/spi_emul.h>

#include <nsi_host_trampolines.h>

#include "gc9a01_emul.h"

#define DT_DRV_COMPAT electronbot_gc9a01_panel

static const struct gpio_dt_spec dc = GPIO_DT_SPEC_INST_GET(0, dc_gpios);
static const struct gpio_dt_spec cs = GPIO_DT_SPEC_INST_GET(0, chip_select_gpios);
static const struct gpio_dt_spec rst = GPIO_DT_SPEC_INST_GET(0, reset_gpios);
static const struct gpio_dt_spec bl = GPIO_DT_SPEC_INST_GET(0, backlight_gpios);

static struct gc9a01_emul_state st;

struct gc9a01_emul_state *gc9a01_emul(void)
{
	return &st;
}

void gc9a01_emul_clear_log(void)
{
	st.log_len = 0;
}

static int level(const struct gpio_dt_spec *spec)
{
	return gpio_emul_output_get(spec->port, spec->pin);
}

bool gc9a01_emul_backlight_on(void)
{
	return level(&bl) == 1;
}

static void on_command(uint8_t cmd)
{
	st.current = cmd;
	st.param_count = 0;
	st.pixel_byte = 0;

	if (cmd == 0x2C) {
		st.ramwr++;
		st.x = st.x0;
		st.y = st.y0;
		return;
	}
	if (cmd == 0x3C) {
		st.ramwrc++;
		return;
	}
	if (st.log_len < GC9A01_LOG_SIZE) {
		st.log[st.log_len++] = (struct gc9a01_cmd_record){
			.cmd = cmd, .time_ms = k_uptime_get(),
		};
	}
}

static void on_pixel_byte(uint8_t b)
{
	st.ram[(st.y * GC9A01_W + st.x) * 3 + st.pixel_byte] = b;
	st.pixel_bytes++;
	if (++st.pixel_byte < 3) {
		return;
	}
	st.pixel_byte = 0;
	if (++st.x > st.x1) {
		st.x = st.x0;
		if (++st.y > st.y1) {
			st.y = st.y0;
		}
	}
}

static void on_parameter(uint8_t b)
{
	const uint8_t *p = st.params;

	if (st.log_len < GC9A01_LOG_SIZE) {     /* full, it keeps the first commands */
		struct gc9a01_cmd_record *rec = &st.log[st.log_len - 1];

		if (rec->len < sizeof(rec->data)) {
			rec->data[rec->len++] = b;
		}
	}
	if (st.param_count < sizeof(st.params)) {
		st.params[st.param_count] = b;
	}
	st.param_count++;
	if (st.param_count == 4 && st.current == 0x2A) {
		st.x0 = p[0] << 8 | p[1];
		st.x1 = p[2] << 8 | p[3];
	} else if (st.param_count == 4 && st.current == 0x2B) {
		st.y0 = p[0] << 8 | p[1];
		st.y1 = p[2] << 8 | p[3];
	} else if (st.param_count == 1 && st.current == 0x36) {
		st.madctl = b;
	} else if (st.param_count == 1 && st.current == 0x3A) {
		st.colmod = b;
	}
}

static int gc9a01_emul_io(const struct emul *target, const struct spi_config *config,
			  const struct spi_buf_set *tx_bufs, const struct spi_buf_set *rx_bufs)
{
	bool data = level(&dc) == 1;

	ARG_UNUSED(target);
	ARG_UNUSED(config);

	if (level(&cs) != 0) {
		st.deselected_writes++;
	}
	if (level(&rst) == 0) {
		st.writes_in_reset++;
	}

	for (size_t i = 0; tx_bufs != NULL && i < tx_bufs->count; i++) {
		const uint8_t *p = tx_bufs->buffers[i].buf;

		for (size_t n = 0; p != NULL && n < tx_bufs->buffers[i].len; n++) {
			if (!data) {
				on_command(p[n]);
			} else if (st.current == 0x2C || st.current == 0x3C) {
				on_pixel_byte(p[n]);
			} else {
				on_parameter(p[n]);
			}
		}
		if (st.real_time && data && tx_bufs->buffers[i].len > 1000) {
			k_usleep(tx_bufs->buffers[i].len * 8 / 42);
		}
	}
	for (size_t i = 0; rx_bufs != NULL && i < rx_bufs->count; i++) {
		if (rx_bufs->buffers[i].buf != NULL) {
			memset(rx_bufs->buffers[i].buf, 0, rx_bufs->buffers[i].len);
		}
	}
	return 0;
}

int gc9a01_emul_save_ppm(const char *path)
{
	/* An existing file is opened for writing (O_WRONLY | O_TRUNC on Linux),
	 * so no creation mode is needed; the test's CMake creates it. */
	static uint8_t row[GC9A01_W * 3];
	static const char header[] = "P6\n240 240\n255\n";
	int fd = nsi_host_open(path, 01 | 01000);

	if (fd < 0) {
		return -EIO;
	}
	/* The panel's subpixels are in BGR order; MADCTL's BGR bit (set by the
	 * original firmware) makes it show memory bytes as R, G, B, which is
	 * what the host SDK sends. Without the bit, red and blue swap. */
	bool rgb = (st.madctl & 0x08) != 0;

	nsi_host_write(fd, header, sizeof(header) - 1);
	for (int y = 0; y < GC9A01_H; y++) {
		for (int x = 0; x < GC9A01_W; x++) {
			const uint8_t *px = &st.ram[(y * GC9A01_W + x) * 3];

			/* 18-bit colour: the panel uses the top 6 bits of each byte. */
			row[3 * x] = (rgb ? px[0] : px[2]) & 0xFC;
			row[3 * x + 1] = px[1] & 0xFC;
			row[3 * x + 2] = (rgb ? px[2] : px[0]) & 0xFC;
		}
		nsi_host_write(fd, row, sizeof(row));
	}
	nsi_host_close(fd);
	return 0;
}

static int gc9a01_emul_init(const struct emul *target, const struct device *parent)
{
	ARG_UNUSED(target);
	ARG_UNUSED(parent);
	return 0;
}

static struct spi_emul_api gc9a01_emul_api = {
	.io = gc9a01_emul_io,
};

/* The emulator needs a device on its node; the application drives the panel
 * itself, so this one does nothing. */
DEVICE_DT_INST_DEFINE(0, NULL, NULL, NULL, NULL, POST_KERNEL,
		      CONFIG_APPLICATION_INIT_PRIORITY, NULL);
EMUL_DT_INST_DEFINE(0, gc9a01_emul_init, NULL, NULL, &gc9a01_emul_api, NULL);
