/*
 * GC9A01 240x240 round LCD, driven like the original firmware (Bsp/screen.cpp):
 * 18-bit colour, chip select held low, and each frame written as four
 * 60-row stripes, the first with RAMWR (0x2C), the rest with 0x3C (continue).
 */
#ifndef ELECTRONBOT_DISPLAY_H_
#define ELECTRONBOT_DISPLAY_H_

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include <zephyr/kernel.h>

/* Reset the panel, send the original init sequence, switch the backlight on. */
int eb_display_init(void);

/* Address window, inclusive (CASET 0x2A / RASET 0x2B). */
int eb_display_set_window(uint16_t x0, uint16_t x1, uint16_t y0, uint16_t y1);

/* Start writing `len` pixel bytes; `append` continues where the last write
 * stopped (0x3C) instead of starting at the window origin (0x2C). The
 * transfer runs in the background (DMA) when the SPI driver can; `data` must
 * stay untouched until eb_display_wait() returns. */
int eb_display_write(const uint8_t *data, size_t len, bool append);

/* Wait for the last write to finish (the original's while (lcd->isBusy)). */
int eb_display_wait(k_timeout_t timeout);

bool eb_display_busy(void);

void eb_display_backlight(bool on);

#endif /* ELECTRONBOT_DISPLAY_H_ */
