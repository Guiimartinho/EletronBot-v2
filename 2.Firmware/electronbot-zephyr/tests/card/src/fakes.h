/* A card, a display and sensors that do what the test says. */
#ifndef CARD_FAKES_H_
#define CARD_FAKES_H_

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "senses.h"

/* A file that make_card.py wrote. */
size_t generated(const char *name, void *to, size_t size);

struct fake_card {
	bool there;
	bool new;               /* it was not started yet */
	int read_ms;            /* how long each reading takes */
	int breaks_after;       /* it is pulled out after so many readings and writings more;
				 * 0: never */
	bool may_write;         /* this test writes to it */

	/* What the firmware did. */
	uint32_t starts, reads, writes;
	bool misaligned;        /* a buffer that its controller could not write to */
	bool left_half;         /* a start after another that failed, with nothing in between */
};
extern struct fake_card card;

#define CARD_BYTES (8 * 1024 * 1024)
extern uint8_t card_image[CARD_BYTES];

/* The card as make_card.py wrote it, */
void card_insert(void);
/* and as it is now. */
void card_insert_again(void);

struct fake_screen {
	uint8_t rgb[240 * 240 * 3];
	bool light;
	uint32_t writes;
	bool touched;           /* pixels changed while they were on their way to the display */
	bool outside;           /* more pixels than the window has */
	bool whole;             /* the window is the whole display */
};
extern struct fake_screen screen;

/* Something the robot notices. */
void notice(enum eb_event event);

#endif /* CARD_FAKES_H_ */
