/*
 * The microSD card: clips (clip.h) in its folder "faces", for the robot to show by itself.
 *
 * One named after something the robot notices, such as wave.ebc or shaken.ebc, is its answer
 * to that; if there are more of them, such as wave-2.ebc, it chooses one. All the others are
 * for now and then.
 *
 * A thread of its own reads the card, ahead of who asks, because a card may take its time.
 * A program on the PC can also list, send and remove clips (messages.h).
 */
#ifndef ELECTRONBOT_CARD_H_
#define ELECTRONBOT_CARD_H_

#include <errno.h>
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

/*
 * For a program on the PC. These wait for the card. They return a negative errno: -ENODEV
 * (no card), -EINVAL (no such name can be, or not the piece that comes next), -ENOENT,
 * -ENOSPC, or another if the card fails.
 */

/* Look for a card now. */
bool eb_card_look(void);

/* The clips from number `first` on that fit in `room` bytes, as in the answer to
 * EB_MESSAGE_LIST (protocol.h). Returns how many; `*all` is how many there are. */
int eb_card_list(uint32_t first, uint8_t *out, size_t room, size_t *used, uint32_t *all);

int eb_card_remove(const char *name);

/* A piece of a clip of `total` bytes. It appears with the last one, and only then does it
 * take the place of one with the same name. `data` has to be aligned to 16 bytes. */
int eb_card_write(const char *name, uint32_t offset, uint32_t total, const uint8_t *data, size_t size);

/* For the shell: write a file of EB_CARD_TEST_KB, read it back, compare it and remove it. The
 * times are in microseconds. -EILSEQ: it is not what was written. */
#define EB_CARD_TEST_KB 64
int eb_card_test(uint32_t *write_us, uint32_t *read_us);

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

static inline bool eb_card_look(void)
{
	return false;
}

static inline void eb_card_get(struct eb_card_view *out)
{
	*out = (struct eb_card_view){ 0 };
}

static inline int eb_card_list(uint32_t first, uint8_t *out, size_t room, size_t *used,
			       uint32_t *all)
{
	return -ENOTSUP;
}

static inline int eb_card_remove(const char *name)
{
	return -ENOTSUP;
}

static inline int eb_card_write(const char *name, uint32_t offset, uint32_t total,
				const uint8_t *data, size_t size)
{
	return -ENOTSUP;
}

#endif

#endif /* ELECTRONBOT_CARD_H_ */
