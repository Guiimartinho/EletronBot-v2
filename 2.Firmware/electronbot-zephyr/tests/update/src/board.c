/*
 * MCUboot's "swap using offset", as far as the firmware can tell (docs/design.md of MCUboot,
 * and what the real one leaves in the emulated board's flash).
 */
#include <string.h>

#include <zephyr/device.h>
#include <zephyr/dfu/mcuboot.h>
#include <zephyr/drivers/flash/flash_simulator.h>
#include <zephyr/sys/byteorder.h>
#include <zephyr/ztest.h>

#include <nsi_host_trampolines.h>

#include "board.h"

/* Its notes, at the end of each place. */
#define SWAP_INFO_FROM_END 40
#define COPY_DONE_FROM_END 32
#define IMAGE_OK_FROM_END  24
#define MAGIC_FROM_END     16

#define IMAGE_MAGIC        0x96f3b83d   /* how a firmware begins */

static const uint8_t magic[16] = {
	0x77, 0xc2, 0x95, 0xf3, 0x60, 0xd2, 0xef, 0x7f,
	0x35, 0x52, 0x50, 0x0f, 0x2c, 0xb6, 0x79, 0x80,
};

uint8_t *flash(void)
{
	size_t size;
	uint8_t *all = flash_simulator_get_memory(DEVICE_DT_GET(DT_NODELABEL(flashcontroller0)), &size);

	zassert_true(size >= NEXT + NEXT_SIZE);
	return all;
}

bool bootloader(void)
{
	static uint8_t kept[2 * SECTOR];
	uint8_t *first = flash() + FIRST, *next = flash() + NEXT, *end = first + FIRST_SIZE;
	int type = mcuboot_swap_type();

	switch (type) {
	case BOOT_SWAP_TYPE_NONE:
		return false;
	case BOOT_SWAP_TYPE_TEST:
		/* The new one is from the second sector on. If the first is not free, the real one
		 * takes it for a mistake, and erases everything. */
		if (sys_get_le32(next) == IMAGE_MAGIC) {
			memset(next, 0xff, NEXT_SIZE);
			return false;
		}
		/* The old one goes to the first. */
		memcpy(kept, first, sizeof(kept));
		memcpy(first, next + SECTOR, sizeof(kept));
		memset(next, 0xff, NEXT_SIZE);
		memcpy(next, kept, sizeof(kept));
		break;
	case BOOT_SWAP_TYPE_REVERT:
		memcpy(kept, first, sizeof(kept));
		memcpy(first, next, sizeof(kept));
		memset(next, 0xff, NEXT_SIZE);
		memcpy(next + SECTOR, kept, sizeof(kept));
		break;
	default:
		ztest_test_fail();
	}
	memset(end - SECTOR, 0xff, SECTOR);
	memcpy(end - MAGIC_FROM_END, magic, sizeof(magic));
	*(end - SWAP_INFO_FROM_END) = type;
	*(end - COPY_DONE_FROM_END) = 1;
	if (type == BOOT_SWAP_TYPE_REVERT) {
		*(end - IMAGE_OK_FROM_END) = 1;
	}
	return true;
}

void load(struct file *to, const char *name)
{
	char path[512];
	long n;
	int fd;

	snprintk(path, sizeof(path), "%s%s.bin", GENERATED_FIRMWARE, name);
	fd = nsi_host_open(path, 0);
	zassert_true(fd >= 0, "%s", path);
	to->size = 0;
	while ((n = nsi_host_read(fd, to->data + to->size, sizeof(to->data) - to->size)) > 0) {
		to->size += n;
	}
	(void)nsi_host_close(fd);
	zassert_between_inclusive(to->size, 0x400 + 900, sizeof(to->data) - 1);
}

uint32_t build(const struct file *f)
{
	/* Its SHA-256 is the last thing in it. */
	return sys_get_be32(f->data + f->size - 32);
}
