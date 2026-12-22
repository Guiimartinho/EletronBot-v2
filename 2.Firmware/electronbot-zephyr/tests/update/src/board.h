/*
 * What is around the firmware: its flash, the bootloader, and files with other firmwares.
 */
#ifndef UPDATE_BOARD_H_
#define UPDATE_BOARD_H_

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define SECTOR     (128 * 1024)
#define FIRST      0x20000
#define FIRST_SIZE (3 * SECTOR)
#define NEXT       0x80000
#define NEXT_SIZE  (4 * SECTOR)

/* All of the flash, to look at and to change. */
uint8_t *flash(void);

/* What MCUboot does with the two places when the board starts: swap them, if the firmware asked
 * for it, or swap them back. True: it did. (The real one does it in tests/renode.) */
bool bootloader(void);

struct file {
	uint8_t data[300 * 1024];
	size_t size;
};

/* One of make_firmware.py's. */
void load(struct file *to, const char *name);

/* The build that it says it is. */
uint32_t build(const struct file *f);

#endif /* UPDATE_BOARD_H_ */
