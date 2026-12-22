/*
 * A new firmware over the USB cable.
 *
 * The flash has two places for one. The firmware that runs is in the first. The next one comes
 * from a program on the PC (protocol.h) and goes straight to the second; if it is whole, and
 * for this board, the bootloader (MCUboot, sysbuild.conf) swaps the two at the next restart.
 * The power may go away at any moment: the bootloader goes on where it was.
 *
 * The new one is on trial until a program has read an answer from it: then the next update can
 * come too. If none does in CONFIG_EB_TRIAL_S, or it hangs before that, the robot restarts and
 * the bootloader puts the old one back.
 */
#ifndef ELECTRONBOT_UPDATE_H_
#define ELECTRONBOT_UPDATE_H_

#include <errno.h>
#include <stddef.h>
#include <stdint.h>

#include "protocol.h"

struct eb_update_view {
	uint32_t build;                 /* the firmware that runs: how its SHA-256 begins */
	enum eb_update_state state;
};

#ifdef CONFIG_EB_UPDATE

/* Before anything else: if this firmware is on trial, its time runs. */
void eb_update_start(void);

/* A piece of a new firmware of `total` bytes. All but the last have a multiple of 4 bytes, and
 * they come in order. 0, or a negative errno: -EINVAL (not the piece that comes next, or not a
 * whole firmware for this board), -EBUSY (this one is still on trial), or another if the flash
 * fails. The flash holds everything up for 1 or 2 s now and then. */
int eb_update_write(uint32_t offset, uint32_t total, const uint8_t *data, size_t size);

/* The one that is in the second place, whoever put it there. */
int eb_update_take(void);

/* This one works: it stays. */
void eb_update_keep(void);

void eb_update_restart(void);

void eb_update_get(struct eb_update_view *out);

#else

static inline void eb_update_start(void)
{
}

static inline int eb_update_write(uint32_t offset, uint32_t total, const uint8_t *data, size_t size)
{
	return -ENOTSUP;
}

static inline void eb_update_keep(void)
{
}

static inline void eb_update_restart(void)
{
}

static inline void eb_update_get(struct eb_update_view *out)
{
	*out = (struct eb_update_view){ 0 };
}

#endif

#endif /* ELECTRONBOT_UPDATE_H_ */
