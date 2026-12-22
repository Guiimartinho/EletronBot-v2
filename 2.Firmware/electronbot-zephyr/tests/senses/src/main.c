/*
 * What the robot notices, on native_sim: the rules on their own (senses.c) in hundreds of
 * made-up worlds, then the firmware's thread (sensors.c) reading the two chips, with Zephyr's
 * drivers, from an emulated bus that it shares with a servo. The time is simulated.
 */
#include <math.h>
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/ztest.h>

#include "protocol.h"
#include "senses.h"
#include "sensors.h"
#include "servo_bus.h"

#include "chips.h"
#include "servo_emul.h"
#include "world.h"

/* ------------------------------------------------------------ the rules */

#define READING_MS 20

static struct eb_senses senses;
static struct world world;
static uint32_t now;
static int seen[EB_EVENTS];

/* So many seconds of the world; how many events there were. */
static int pass(double seconds)
{
	int events = 0;

	for (int i = 0; i < (int)(seconds * 1000 / READING_MS); i++) {
		float accel[3], rate[3];
		enum eb_event event;

		now += READING_MS;
		world_next(&world, accel, rate);
		event = eb_senses_body(&senses, accel, rate, now, world_moving(&world));
		if (event != EB_EVENT_NONE) {
			seen[event]++;
			events++;
		}
	}
	return events;
}

/* A robot that has been standing for some seconds. */
static void stand(uint32_t seed)
{
	memset(&senses, 0, sizeof(senses));
	memset(seen, 0, sizeof(seen));
	now = 1000;
	world_init(&world, seed);
	zassert_equal(pass(3), 0);
	zassert_true(senses.rested, "world %u: it does not see that it stands", seed);
}

static void take(void)
{
	world_go(&world, LIFT);
	(void)pass(0.7);
	world_go(&world, IN_A_HAND);
	(void)pass(1.5);
}

ZTEST(rules, test_nobody_lifts_it)
{
	static const char *const name[] = { "alone", "typing", "knocks", "dancing", "turned" };

	for (int scene = ON_THE_TABLE; scene <= TURNED; scene++) {
		for (uint32_t k = 0; k < 40; k++) {
			stand(1000 * scene + k);
			world_go(&world, scene);
			zassert_equal(pass(60), 0, "%s, world %u: event %d", name[scene], k, senses.event);
			zassert_false(senses.held);
		}
	}
}

ZTEST(rules, test_lifted_and_put_down)
{
	int up = 0, down = 0;

	for (uint32_t k = 0; k < 300; k++) {
		stand(50000 + k);
		take();
		zassert_equal(seen[EB_EVENT_SHAKEN], 0, "world %u", k);
		zassert_equal(seen[EB_EVENT_PUT_DOWN], 0, "world %u", k);
		if (!senses.held) {
			continue;       /* a very quiet hand */
		}
		up++;
		zassert_equal(seen[EB_EVENT_PICKED_UP], 1);
		/* It is in the hand for as long as it takes, also while who holds it walks. */
		world_go(&world, k % 2 ? WALK : IN_A_HAND);
		zassert_equal(pass(20), 0, "world %u: event %d", k, senses.event);
		world_go(&world, k % 5 ? ON_THE_TABLE : DANCE);
		(void)pass(4);
		down += !senses.held && seen[EB_EVENT_PUT_DOWN] == 1;
		zassert_equal(seen[EB_EVENT_PICKED_UP], 1, "world %u: lifted again", k);
	}
	TC_PRINT("lifted: %d of 300; put down: %d of them\n", up, down);
	zassert_true(up >= 290);
	zassert_true(down >= up * 97 / 100);
}

ZTEST(rules, test_shaken)
{
	int noticed = 0;

	for (uint32_t k = 0; k < 300; k++) {
		stand(90000 + k);
		take();
		world_go(&world, SHAKE);
		(void)pass(2);
		zassert_true(seen[EB_EVENT_SHAKEN] <= 1, "once is enough");
		zassert_true(senses.held);
		noticed += seen[EB_EVENT_SHAKEN];
	}
	TC_PRINT("shaken: %d of 300\n", noticed);
	zassert_true(noticed >= 295);
	/* Again, after a rest. */
	world_go(&world, IN_A_HAND);
	(void)pass(2);
	world_go(&world, SHAKE);
	(void)pass(2);
	zassert_equal(seen[EB_EVENT_SHAKEN], 2);
}

ZTEST(rules, test_switched_on_in_a_hand)
{
	/* It does not know how it stands: it waits until it is put down somewhere. */
	memset(&senses, 0, sizeof(senses));
	memset(seen, 0, sizeof(seen));
	world_init(&world, 7);
	world_go(&world, WALK);
	zassert_equal(pass(20), 0);
	world_go(&world, ON_THE_TABLE);
	zassert_equal(pass(5), 0);
	take();
	zassert_equal(seen[EB_EVENT_PICKED_UP], 1);
}

/* The hand: what the sensor reports, and when (ms). */
struct report {
	uint16_t flags;
	uint16_t after;
};

#define UP     BIT(0)
#define DOWN   BIT(1)
#define LEFT   BIT(2)
#define RIGHT  BIT(3)
#define NEAR   BIT(4)
#define AWAY   BIT(5)
#define CW     BIT(6)
#define CCW    BIT(7)
#define WAVE   BIT(8)

static int hand(const struct report *reports, int n, enum eb_event *out, bool itself)
{
	int events = 0;

	memset(&senses, 0, sizeof(senses));
	now = 5000;
	for (int i = 0; i < n; i++) {
		for (int ms = 0; ms < reports[i].after; ms += 60) {
			enum eb_event event = eb_senses_hand(&senses, 0, now += 60, itself);

			if (event != EB_EVENT_NONE) {
				out[events++] = event;
			}
		}
		if (reports[i].flags != 0) {
			enum eb_event event = eb_senses_hand(&senses, reports[i].flags, now += 60, itself);

			if (event != EB_EVENT_NONE) {
				out[events++] = event;
			}
		}
	}
	return events;
}

#define HAND(expected, ...)                                                                  \
	do {                                                                                 \
		const struct report reports[] = { __VA_ARGS__, { 0, 1500 } };                \
		enum eb_event got[8] = { 0 };                                                \
		int n = hand(reports, ARRAY_SIZE(reports), got, false);                      \
		zassert_equal(n, 1, "%d events, the first %d", n, got[0]);                   \
		zassert_equal(got[0], expected, "%d", got[0]);                               \
		zassert_equal(senses.count, 1);                                              \
	} while (0)

ZTEST(rules, test_a_hand)
{
	HAND(EB_EVENT_UP, { UP, 0 });
	HAND(EB_EVENT_DOWN, { DOWN, 0 });
	HAND(EB_EVENT_LEFT, { LEFT, 0 });
	HAND(EB_EVENT_RIGHT, { RIGHT, 0 });
	/* The hand goes back: that is not another gesture. */
	HAND(EB_EVENT_LEFT, { LEFT, 0 }, { RIGHT, 420 });
	HAND(EB_EVENT_RIGHT, { RIGHT, 0 }, { LEFT, 240 });
	/* It comes in from a side before it comes near. */
	HAND(EB_EVENT_NEAR, { UP, 0 }, { NEAR, 240 });
	HAND(EB_EVENT_AWAY, { AWAY, 0 }, { DOWN, 120 });
	HAND(EB_EVENT_CLOCKWISE, { RIGHT, 0 }, { CW, 200 });
	HAND(EB_EVENT_COUNTERCLOCKWISE, { CCW, 0 });
	/* A wave, for the sensor or only by its passes. */
	HAND(EB_EVENT_WAVE, { LEFT, 0 }, { RIGHT, 200 }, { WAVE, 200 });
	HAND(EB_EVENT_WAVE, { LEFT, 0 }, { RIGHT, 240 }, { LEFT, 240 });
}

ZTEST(rules, test_two_gestures)
{
	const struct report reports[] = { { LEFT, 0 }, { LEFT, 1200 }, { NEAR, 1200 }, { 0, 1000 } };
	enum eb_event got[8] = { 0 };

	zassert_equal(hand(reports, ARRAY_SIZE(reports), got, false), 3);
	zassert_true(got[0] == EB_EVENT_LEFT && got[1] == EB_EVENT_LEFT && got[2] == EB_EVENT_NEAR);
	/* What the robot itself moves is not a hand. */
	zassert_equal(hand(reports, ARRAY_SIZE(reports), got, true), 0);
}

ZTEST_SUITE(rules, NULL, NULL, NULL, NULL, NULL);

/* ------------------------------------------------- the firmware's thread */

static uint8_t status[EB_STATUS_BYTES];

static void look(void)
{
	memset(status, 0, sizeof(status));
	eb_sensors_status(status);
}

static void *start(void)
{
	zassert_ok(eb_servo_bus_init());
	eb_sensors_start();
	k_msleep(3000);
	return NULL;
}

#ifdef CONFIG_TEST_NO_SENSORS

ZTEST(thread, test_they_are_not_there)
{
	look();
	zassert_equal(status[EB_STATUS_MISSING_OFF], EB_STATUS_NO_GESTURES | EB_STATUS_NO_MOTION);
	zassert_equal(status[EB_STATUS_EVENT_OFF], 0);
	zassert_equal(status[EB_STATUS_FLAGS_OFF], 0);
	zassert_equal(chips.readings, 0);
	/* Connected later, they stay out until the next start: nothing wakes them up. */
	chips.no_motion = chips.no_gestures = false;
	k_msleep(20000);
	zassert_equal(chips.readings, 0);
}

#else

static int event_now(void)
{
	look();
	return status[EB_STATUS_EVENT_OFF] & 0x0f;
}

static int count_now(void)
{
	look();
	return status[EB_STATUS_EVENT_OFF] >> 4;
}

static bool held_now(void)
{
	look();
	return (status[EB_STATUS_FLAGS_OFF] & EB_STATUS_HELD) != 0;
}

/* Standing on the table, and quiet. */
static void rest(void *unused)
{
	ARG_UNUSED(unused);
	chips.no_motion = chips.no_gestures = chips.lost_power = false;
	chips.hand = 0;
	world_go(&chips.world, ON_THE_TABLE);
	k_msleep(9000);         /* also for one that was lost */
	look();
	zassert_equal(status[EB_STATUS_MISSING_OFF], 0);
	zassert_false(held_now());
}

ZTEST(thread, test_the_chips_are_set_up)
{
	zassert_equal(chips.imu[0x6b] & 0x40, 0, "the motion sensor sleeps");
	zassert_equal(chips.imu[0x1a], 5, "its 10 Hz filter");
	zassert_equal(chips.imu[0x1c] >> 3, 2, "8 g");
	zassert_equal(chips.imu[0x1b] >> 3, 1, "500 degrees per second");
	zassert_equal(chips.paj[0][0x41], 0xff, "the gestures");
	zassert_equal(chips.paj[0][0x42], 0x01, "and the wave");
}

ZTEST(thread, test_standing)
{
	int8_t up;

	look();
	up = (int8_t)status[EB_STATUS_ACCEL_OFF + 2];
	zassert_within((int8_t)status[EB_STATUS_ACCEL_OFF], 0, 6);
	zassert_within((int8_t)status[EB_STATUS_ACCEL_OFF + 1], 0, 6);
	zassert_within(up, 64, 6, "up is %d", up);
	/* 50 readings a second, less what they take. */
	chips.readings = 0;
	k_msleep(1000);
	zassert_within(chips.readings, 48, 3, "%u", chips.readings);
}

ZTEST(thread, test_lifted_shaken_and_put_down)
{
	int before = count_now();

	world_go(&chips.world, LIFT);
	k_msleep(1500);
	zassert_equal(event_now(), EB_EVENT_PICKED_UP);
	zassert_true(held_now());
	world_go(&chips.world, SHAKE);
	k_msleep(2000);
	zassert_equal(event_now(), EB_EVENT_SHAKEN);
	zassert_true(held_now());
	world_go(&chips.world, ON_THE_TABLE);
	k_msleep(4000);
	zassert_equal(event_now(), EB_EVENT_PUT_DOWN);
	zassert_false(held_now());
	zassert_equal((count_now() - before) & 15, 3);
}

ZTEST(thread, test_a_hand_in_front_of_it)
{
	static const struct {
		uint16_t flag;
		enum eb_event event;
	} cases[] = {
		{ UP, EB_EVENT_UP }, { DOWN, EB_EVENT_DOWN }, { LEFT, EB_EVENT_LEFT },
		{ RIGHT, EB_EVENT_RIGHT }, { NEAR, EB_EVENT_NEAR }, { AWAY, EB_EVENT_AWAY },
		{ CW, EB_EVENT_CLOCKWISE }, { CCW, EB_EVENT_COUNTERCLOCKWISE },
		{ WAVE, EB_EVENT_WAVE },
	};

	/* Twice, so the counter goes past 15. */
	for (int i = 0; i < 2 * (int)ARRAY_SIZE(cases); i++) {
		int before = count_now();

		chips.hand = cases[i % ARRAY_SIZE(cases)].flag;
		k_msleep(1500);
		zassert_equal(event_now(), cases[i % ARRAY_SIZE(cases)].event, "%d", event_now());
		zassert_equal((count_now() - before) & 15, 1);
	}
	zassert_equal(status[EB_STATUS_FLAGS_OFF], 0);
}

ZTEST(thread, test_what_it_moves_itself)
{
	int before = count_now();

	/* An arm in front of the sensor, or the waist, which turns it. */
	eb_sensors_moved(true);
	chips.hand = LEFT;
	k_msleep(1500);
	zassert_equal(count_now(), before);
	/* It does not see the head. */
	eb_sensors_moved(false);
	chips.hand = LEFT;
	k_msleep(1500);
	zassert_equal(event_now(), EB_EVENT_LEFT);
}

ZTEST(thread, test_one_that_stops_answering)
{
	chips.no_motion = true;
	k_msleep(1500);
	look();
	zassert_equal(status[EB_STATUS_MISSING_OFF], EB_STATUS_NO_MOTION);
	zassert_equal(status[EB_STATUS_ACCEL_OFF + 2], 0);
	chips.hand = RIGHT;             /* the other goes on */
	k_msleep(1500);
	zassert_equal(event_now(), EB_EVENT_RIGHT);
	chips.no_gestures = true;
	k_msleep(3000);
	look();
	zassert_equal(status[EB_STATUS_MISSING_OFF], EB_STATUS_NO_MOTION | EB_STATUS_NO_GESTURES);
	rest(NULL);                     /* and they come back */

	chips.lost_power = true;        /* it answers, but it sleeps */
	k_msleep(1500);
	look();
	zassert_equal(status[EB_STATUS_MISSING_OFF], EB_STATUS_NO_MOTION);
}

ZTEST(thread, test_the_servo_on_the_same_bus)
{
	servo_emul(6)->enabled = true;
	for (int i = 0; i < 500; i++) {
		float reply;

		zassert_ok(eb_servo_command(6, EB_SERVO_OP_SET_ANGLE, (float)i, &reply));
		zassert_equal(reply, (float)i);
		k_msleep(3);
	}
	look();
	zassert_equal(status[EB_STATUS_MISSING_OFF], 0);
}

#endif /* CONFIG_TEST_NO_SENSORS */

ZTEST_SUITE(thread, NULL, start, COND_CODE_1(CONFIG_TEST_NO_SENSORS, (NULL), (rest)), NULL, NULL);
