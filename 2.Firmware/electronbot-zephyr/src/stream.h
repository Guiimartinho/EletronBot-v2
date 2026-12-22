/*
 * The frame stream: the original firmware's main loop (UserApp/main.cpp).
 *
 * For each of the 4 chunks of a frame the device sends 32 bytes of status
 * (joint angles), the host then sends 84 x 512 bytes plus 224 bytes: 43200
 * bytes of pixels (60 rows) and 32 bytes of extra data (enable flag and six
 * joint set-points). After the 4th chunk the joints are updated.
 */
#ifndef ELECTRONBOT_STREAM_H_
#define ELECTRONBOT_STREAM_H_

#include <stdint.h>

#include "robot.h"

struct eb_stream_stats {
	uint32_t chunks;
	uint32_t frames;
	uint32_t resyncs;     /* host stopped mid-frame; restarted at chunk 0 */
	uint32_t bad_chunks;  /* transfers with an unexpected length, dropped */
	uint32_t lcd_timeouts;
};

/* Run the stream forever. */
void eb_stream_run(struct eb_robot *robot);

void eb_stream_get_stats(struct eb_stream_stats *out);

/* The robot it runs, for the shell; NULL before eb_stream_run(). */
const struct eb_robot *eb_stream_robot(void);

#endif /* ELECTRONBOT_STREAM_H_ */
