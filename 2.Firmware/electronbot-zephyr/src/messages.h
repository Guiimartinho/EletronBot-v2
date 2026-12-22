/*
 * Messages from a program on the PC, between its frames (protocol.h): what this firmware is,
 * the clips on the microSD card, and a new firmware (update.h).
 *
 * A thread of its own attends to them, one at a time, because a card may take its time. The
 * stream lends it the buffer the message came in, and goes on with the rest meanwhile.
 */
#ifndef ELECTRONBOT_MESSAGES_H_
#define ELECTRONBOT_MESSAGES_H_

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Start the thread. */
void eb_messages_start(void);

/* Attend to the message in these `len` bytes, which have to stay until the event
 * EB_LINK_ANSWER (usb_link.h). False: this is no message. */
bool eb_messages_take(const uint8_t *data, size_t len);

/* After that event: what to answer. Only then it can take the next one. */
const uint8_t *eb_messages_answer(size_t *len);

/* The host has read that answer. True: it asked for a restart, and this is the time for it. */
bool eb_messages_answered(void);

#endif /* ELECTRONBOT_MESSAGES_H_ */
