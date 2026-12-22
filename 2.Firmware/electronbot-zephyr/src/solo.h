/*
 * The display while no program on the PC sends pictures: the robot's own face (life.h), or
 * a clip from the microSD card (card.h).
 *
 * It draws in a buffer that the stream lends it: one half is drawn while the other goes to
 * the display. Each picture is only the part where something is, or was.
 */
#ifndef ELECTRONBOT_SOLO_H_
#define ELECTRONBOT_SOLO_H_

#include <stdbool.h>
#include <stdint.h>

#include "face.h"
#include "senses.h"

struct eb_solo_view {
	const struct eb_face *face;
	uint32_t pictures;      /* of the face, since the firmware started */
	uint32_t draw_us;       /* what the last one took to draw */
	bool dark;              /* the display is off: it sleeps */
};

#ifdef CONFIG_EB_LIFE

/* `buf` holds EB_RX_XFER_BYTES, and is nobody else's until eb_solo_stop(). */
void eb_solo_start(uint8_t *buf);

/* Draw the next rows, if it is time for them. Call it again in as many ms as it returns. */
uint32_t eb_solo_step(void);

/* The buffer and the display are the stream's again. */
void eb_solo_stop(void);

/* Ten seconds with an expression, or with one colour (0xRRGGBB) on the whole display. From
 * any thread. */
void eb_solo_show(enum eb_look look);
void eb_solo_fill(uint32_t rgb);

/* A clip that answers to `event`; for EB_EVENT_NONE, one of the others. */
void eb_solo_play(enum eb_event event);

void eb_solo_get(struct eb_solo_view *out);

#else

static inline void eb_solo_start(uint8_t *buf)
{
	(void)buf;
}

static inline uint32_t eb_solo_step(void)
{
	return INT32_MAX;
}

static inline void eb_solo_stop(void)
{
}

static inline void eb_solo_show(enum eb_look look)
{
	(void)look;
}

#endif

#endif /* ELECTRONBOT_SOLO_H_ */
