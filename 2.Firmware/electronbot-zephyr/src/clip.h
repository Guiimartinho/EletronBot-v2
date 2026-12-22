/*
 * Clips: pictures and animations for the display, in files that a program on the PC writes
 * (3.Software/electronbot-sdk/python/ebclip.py, which also describes the format). A picture
 * has only the part that changes, in runs of pixels of 16 bits.
 *
 * Only the arithmetic: solo.c takes the file from the card and the pixels to the display.
 */
#ifndef ELECTRONBOT_CLIP_H_
#define ELECTRONBOT_CLIP_H_

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum eb_clip_step {
	EB_CLIP_MORE,           /* it needs more of the file */
	EB_CLIP_PICTURE,        /* a picture begins: ms, x, y, w and h have it */
	EB_CLIP_FULL,           /* there is no room for more pixels */
	EB_CLIP_DONE,           /* that was the picture's last pixel */
	EB_CLIP_END,            /* there are no more pictures */
	EB_CLIP_BAD,            /* it is not a clip */
};

struct eb_clip {
	uint8_t times;          /* how many times to show it all */
	uint16_t pictures;      /* still to come */

	/* The picture: how long it stays, and the part that changes, if any (w is not 0). */
	uint16_t ms;
	uint8_t x, y, w, h;

	uint32_t pixels;        /* still to come */
	uint8_t head[12];       /* a header may come in pieces, */
	uint8_t have;
	uint8_t run;            /* and so may a run: this many pixels are left, */
	bool same;              /* all of them like this one, */
	bool known;             /* if it came already */
	uint8_t rgb[3];
	bool half;              /* and so may a pixel */
	uint8_t low;
	enum { EB_CLIP_FILE, EB_CLIP_HEAD, EB_CLIP_PIXELS, EB_CLIP_OVER, EB_CLIP_BROKEN } state;
};

/* Before the first piece of a file. */
void eb_clip_begin(struct eb_clip *c);

/* Go on with the `len` bytes at `data`, from which it takes what it uses, until there is
 * something to tell. The pixels, 3 bytes each (R, G, B), go to `rgb`, after the `*made`
 * that are already there; there is room for `room`. */
enum eb_clip_step eb_clip_take(struct eb_clip *c, const uint8_t **data, size_t *len, uint8_t *rgb,
			       size_t room, size_t *made);

#endif /* ELECTRONBOT_CLIP_H_ */
