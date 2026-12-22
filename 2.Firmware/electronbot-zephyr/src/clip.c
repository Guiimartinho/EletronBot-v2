#include <string.h>

#include <zephyr/sys/byteorder.h>
#include <zephyr/sys/util.h>

#include "clip.h"
#include "protocol.h"

#define FILE_HEAD       12
#define PICTURE_HEAD    6

void eb_clip_begin(struct eb_clip *c)
{
	memset(c, 0, sizeof(*c));
}

static uint8_t next(const uint8_t **data, size_t *len)
{
	(*len)--;
	return *(*data)++;
}

/* A header of `size` bytes: true once all of it came. */
static bool head(struct eb_clip *c, size_t size, const uint8_t **data, size_t *len)
{
	while (c->have < size && *len > 0) {
		c->head[c->have++] = next(data, len);
	}
	if (c->have < size) {
		return false;
	}
	c->have = 0;
	return true;
}

static enum eb_clip_step broken(struct eb_clip *c)
{
	c->state = EB_CLIP_BROKEN;
	return EB_CLIP_BAD;
}

/* The next pixel of the file, in c->rgb: true once all of it came. */
static bool pixel(struct eb_clip *c, const uint8_t **data, size_t *len)
{
	uint16_t v;

	if (!c->half) {
		if (*len == 0) {
			return false;
		}
		c->low = next(data, len);
		c->half = true;
	}
	if (*len == 0) {
		return false;
	}
	v = next(data, len) << 8 | c->low;
	c->half = false;
	/* All bits set is white: the highest bits of each colour fill its lowest ones. */
	c->rgb[0] = (v >> 11) << 3 | v >> 13;
	c->rgb[1] = (v >> 5 & 63) << 2 | (v >> 9 & 3);
	c->rgb[2] = (v & 31) << 3 | (v >> 2 & 7);
	return true;
}

static enum eb_clip_step pixels(struct eb_clip *c, const uint8_t **data, size_t *len, uint8_t *rgb,
				size_t room, size_t *made)
{
	uint8_t *out = rgb + *made * EB_BYTES_PER_PIXEL;

	while (c->pixels > 0) {
		size_t n = 1;

		if (*made == room) {
			return EB_CLIP_FULL;
		}
		if (c->run == 0) {
			uint8_t control;

			if (*len == 0) {
				return EB_CLIP_MORE;
			}
			control = next(data, len);
			c->same = control > 127;
			c->known = false;
			c->run = c->same ? control - 126 : control + 1;
			if (c->run > c->pixels) {
				return broken(c);
			}
		}
		if (!c->known) {
			if (!pixel(c, data, len)) {
				return EB_CLIP_MORE;
			}
			c->known = c->same;
		}
		if (c->same) {
			n = MIN(c->run, room - *made);
		}
		c->run -= n;
		c->pixels -= n;
		*made += n;
		for (; n > 0; n--) {
			*out++ = c->rgb[0];
			*out++ = c->rgb[1];
			*out++ = c->rgb[2];
		}
	}
	c->state = c->pictures > 0 ? EB_CLIP_HEAD : EB_CLIP_OVER;
	return EB_CLIP_DONE;
}

enum eb_clip_step eb_clip_take(struct eb_clip *c, const uint8_t **data, size_t *len, uint8_t *rgb,
			       size_t room, size_t *made)
{
	switch (c->state) {
	case EB_CLIP_FILE:
		if (!head(c, FILE_HEAD, data, len)) {
			return EB_CLIP_MORE;
		}
		c->pictures = sys_get_le16(&c->head[4]);
		c->times = c->head[6];
		if (memcmp(c->head, "EBC1", 4) != 0 || c->pictures == 0) {
			return broken(c);
		}
		c->state = EB_CLIP_HEAD;
		__fallthrough;
	case EB_CLIP_HEAD:
		if (!head(c, PICTURE_HEAD, data, len)) {
			return EB_CLIP_MORE;
		}
		c->ms = sys_get_le16(&c->head[0]);
		c->x = c->head[2];
		c->y = c->head[3];
		c->w = c->head[4];
		c->h = c->head[5];
		if (c->x + c->w > EB_LCD_W || c->y + c->h > EB_LCD_H || (c->w == 0) != (c->h == 0)) {
			return broken(c);
		}
		c->pictures--;
		c->pixels = c->w * c->h;
		c->run = 0;
		c->half = false;
		/* A picture that changes nothing has no pixels to take. */
		c->state = c->pixels > 0 ? EB_CLIP_PIXELS :
			   c->pictures > 0 ? EB_CLIP_HEAD : EB_CLIP_OVER;
		return EB_CLIP_PICTURE;
	case EB_CLIP_PIXELS:
		return pixels(c, data, len, rgb, room, made);
	case EB_CLIP_OVER:
		return EB_CLIP_END;
	default:
		return EB_CLIP_BAD;
	}
}
