/*
 * Emulated GC9A01 panel on the emulated SPI bus: follows the DC, CS and
 * reset lines like the real controller, records every command with its
 * parameters and the time it arrived, and keeps the panel memory.
 */
#ifndef GC9A01_EMUL_H_
#define GC9A01_EMUL_H_

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define GC9A01_W 240
#define GC9A01_H 240
#define GC9A01_LOG_SIZE 128

struct gc9a01_cmd_record {
	uint8_t cmd;
	uint8_t len;
	uint8_t data[16];
	int64_t time_ms;
};

struct gc9a01_emul_state {
	struct gc9a01_cmd_record log[GC9A01_LOG_SIZE]; /* all but pixel writes */
	size_t log_len;
	uint8_t ram[GC9A01_W * GC9A01_H * 3];          /* bytes as received */
	uint16_t x0, x1, y0, y1;
	uint16_t x, y;
	uint8_t pixel_byte;
	uint8_t madctl, colmod;
	uint8_t current;                                 /* last command, */
	uint8_t params[4];                               /* its first parameters, */
	size_t param_count;                              /* and how many came */
	uint32_t ramwr, ramwrc;                          /* 0x2C and 0x3C */
	uint32_t pixel_bytes;
	uint32_t deselected_writes;                      /* traffic with CS released */
	uint32_t writes_in_reset;                        /* traffic with RST asserted */
	bool real_time;                                  /* pixels take as long as at 42 MHz */
};

struct gc9a01_emul_state *gc9a01_emul(void);
void gc9a01_emul_clear_log(void);
bool gc9a01_emul_backlight_on(void);

/* The panel memory as a PPM image (P6). The host SDK sends OpenCV pixels,
 * B, G, R, and MADCTL 0x18 makes the panel read them in that order. */
int gc9a01_emul_save_ppm(const char *path);

#endif /* GC9A01_EMUL_H_ */
