#include <errno.h>
#include <string.h>

#include <zephyr/drivers/disk.h>
#include <zephyr/init.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/util.h>

#include <nsi_host_trampolines.h>

#include "display.h"
#include "fakes.h"
#include "protocol.h"
#include "sensors.h"

size_t generated(const char *name, void *to, size_t size)
{
	char path[512];
	size_t got = 0;
	long n;
	int fd;

	snprintk(path, sizeof(path), "%s%s", GENERATED, name);
	fd = nsi_host_open(path, 0);
	if (fd < 0) {
		return 0;
	}
	while (got < size && (n = nsi_host_read(fd, (uint8_t *)to + got, size - got)) > 0) {
		got += n;
	}
	(void)nsi_host_close(fd);
	return got;
}

/* ------------------------------------------------------------------ the card */

#define SECTOR 512

struct fake_card card;
uint8_t card_image[CARD_BYTES];
static bool started, half_started;

void card_insert(void)
{
	(void)generated("card.img", card_image, sizeof(card_image));
	card_insert_again();
}

void card_insert_again(void)
{
	card.there = card.new = true;
	card.read_ms = card.breaks_after = 0;
}

/* As sdmmc_stm32.c does: a start that fails leaves its DMA channel taken. */
static int start(struct disk_info *disk)
{
	ARG_UNUSED(disk);
	card.starts++;
	if (half_started) {
		card.left_half = true;
		return -EBUSY;
	}
	if (!card.there) {
		half_started = true;
		return -EIO;
	}
	started = true;
	card.new = false;
	return 0;
}

static int status(struct disk_info *disk)
{
	ARG_UNUSED(disk);
	return started ? DISK_STATUS_OK : DISK_STATUS_NOMEDIA;
}

static bool answers(const uint8_t *buf, uint32_t sector, uint32_t count)
{
	card.misaligned |= (uintptr_t)buf % 16 != 0;
	if (card.breaks_after > 0 && --card.breaks_after == 0) {
		card.there = false;
	}
	return card.there && !card.new && started && (sector + count) * SECTOR <= CARD_BYTES;
}

static int read(struct disk_info *disk, uint8_t *to, uint32_t sector, uint32_t count)
{
	ARG_UNUSED(disk);
	card.reads++;
	if (card.read_ms > 0) {
		k_msleep(card.read_ms);
	}
	if (!answers(to, sector, count)) {
		return -EIO;
	}
	memcpy(to, card_image + sector * SECTOR, count * SECTOR);
	return 0;
}

static int write(struct disk_info *disk, const uint8_t *from, uint32_t sector, uint32_t count)
{
	ARG_UNUSED(disk);
	card.writes++;
	if (!answers(from, sector, count)) {
		return -EIO;
	}
	memcpy(card_image + sector * SECTOR, from, count * SECTOR);
	return 0;
}

static int control(struct disk_info *disk, uint8_t what, void *to)
{
	switch (what) {
	case DISK_IOCTL_CTRL_INIT:
		return start(disk);
	case DISK_IOCTL_CTRL_DEINIT:
		started = half_started = false;
		return 0;
	case DISK_IOCTL_GET_SECTOR_COUNT:
		*(uint32_t *)to = CARD_BYTES / SECTOR;
		return 0;
	case DISK_IOCTL_GET_SECTOR_SIZE:
		*(uint32_t *)to = SECTOR;
		return 0;
	case DISK_IOCTL_CTRL_SYNC:
		return 0;
	default:
		return -EINVAL;
	}
}

static const struct disk_operations operations = {
	.init = start,
	.status = status,
	.read = read,
	.write = write,
	.ioctl = control,
};
static struct disk_info disk = { .name = "SD", .ops = &operations };

static int plug_in(void)
{
	return disk_access_register(&disk);
}
SYS_INIT(plug_in, APPLICATION, CONFIG_KERNEL_INIT_PRIORITY_DEFAULT);

/* --------------------------------------------------------------- the display */

struct fake_screen screen = { .light = true, .whole = true };
static struct {
	int x, y, w, h;
	size_t at;                      /* the next pixel of the window */
	const uint8_t *data;            /* on its way */
	size_t len;
	uint8_t was[EB_RX_XFER_BYTES];
} lcd = { 0, 0, EB_LCD_W, EB_LCD_H };

int eb_display_set_window(uint16_t x0, uint16_t x1, uint16_t y0, uint16_t y1)
{
	lcd.x = x0;
	lcd.y = y0;
	lcd.w = x1 + 1 - x0;
	lcd.h = y1 + 1 - y0;
	lcd.at = 0;
	screen.outside |= x1 >= EB_LCD_W || y1 >= EB_LCD_H || x1 < x0 || y1 < y0;
	screen.whole = lcd.w == EB_LCD_W && lcd.h == EB_LCD_H;
	return 0;
}

int eb_display_wait(k_timeout_t timeout)
{
	ARG_UNUSED(timeout);
	if (lcd.data != NULL) {
		screen.touched |= memcmp(lcd.data, lcd.was, lcd.len) != 0;
		lcd.data = NULL;
	}
	return 0;
}

int eb_display_write(const uint8_t *data, size_t len, bool append)
{
	screen.writes++;
	screen.touched |= lcd.data != NULL;     /* the last one was not waited for */
	if (!append) {
		lcd.at = 0;
	}
	if (len % 3 != 0 || len > sizeof(lcd.was) || lcd.at + len / 3 > (size_t)(lcd.w * lcd.h)) {
		screen.outside = true;
		return -EINVAL;
	}
	lcd.data = data;
	lcd.len = len;
	memcpy(lcd.was, data, len);
	for (size_t i = 0; i < len; i += 3, lcd.at++) {
		size_t x = lcd.x + lcd.at % lcd.w, y = lcd.y + lcd.at / lcd.w;

		memcpy(&screen.rgb[(y * EB_LCD_W + x) * 3], &data[i], 3);
	}
	return 0;
}

void eb_display_backlight(bool on)
{
	screen.light = on;
}

/* --------------------------------------------------------------- the sensors */

static struct eb_sensors_view senses = { .gestures = true };

void notice(enum eb_event event)
{
	senses.senses.event = event;
	senses.senses.count = (senses.senses.count + 1) & 15;
}

void eb_sensors_get(struct eb_sensors_view *out)
{
	*out = senses;
}
