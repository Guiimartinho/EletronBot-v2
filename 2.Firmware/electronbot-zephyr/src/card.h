/*
 * The microSD card: clips (clip.h) in its folder "faces", for the robot to show by itself.
 *
 * One named after something the robot notices, such as wave.ebc or shaken.ebc, is its answer
 * to that; if there are more of them, such as wave-2.ebc, it chooses one. All the others are
 * for now and then.
 *
 * A thread of its own reads the card, ahead of who asks, because a card may take its time.
 */
#ifndef ELECTRONBOT_CARD_H_
#define ELECTRONBOT_CARD_H_

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "senses.h"

/* For the shell. */
struct eb_card_view {
	bool mounted;
	uint8_t clips[EB_EVENTS];       /* for each thing it notices; [EB_EVENT_NONE]: the others */
	uint32_t free_kb, size_kb;
	uint32_t read, read_us;         /* bytes of the last clip, and the time they took */
};

#ifdef CONFIG_EB_CARD

/* Start the thread. It looks for a card now and then. */
void eb_card_start(void);

/* Start to read a clip that answers to `event`, or, for EB_EVENT_NONE, one of the others.
 * `any` is a random number, to choose one. False: there is none. */
bool eb_card_open(enum eb_event event, uint32_t any);

/* The same one again, from its beginning. */
void eb_card_again(void);

/* What comes next of it: `*len` bytes, 0 at its end. NULL: it has not come from the card
 * yet. Then say how many of them were used. */
const uint8_t *eb_card_data(size_t *len);
void eb_card_used(size_t bytes);

/* Enough of it. */
void eb_card_close(void);

void eb_card_get(struct eb_card_view *out);

#else

static inline void eb_card_start(void)
{
}

static inline bool eb_card_open(enum eb_event event, uint32_t any)
{
	(void)event;
	(void)any;
	return false;
}

static inline void eb_card_again(void)
{
}

static inline const uint8_t *eb_card_data(size_t *len)
{
	*len = 0;
	return NULL;
}

static inline void eb_card_used(size_t bytes)
{
	(void)bytes;
}

static inline void eb_card_close(void)
{
}

#endif

#endif /* ELECTRONBOT_CARD_H_ */
