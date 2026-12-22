/*
 * The chip's independent watchdog: if the firmware stops going round its loop,
 * the chip restarts, and the motors are turned off at the start (robot.c).
 * Boards without a `watchdog0` alias, such as the emulated one, have none.
 */
#ifndef ELECTRONBOT_WATCHDOG_H_
#define ELECTRONBOT_WATCHDOG_H_

#include <stdbool.h>

/* Start it; from here on it must be fed every CONFIG_EB_WATCHDOG_MS. */
void eb_watchdog_start(void);
void eb_watchdog_feed(void);

/* Stop feeding it, to see it restart the chip. Returns false without one. */
bool eb_watchdog_starve(void);

#endif /* ELECTRONBOT_WATCHDOG_H_ */
