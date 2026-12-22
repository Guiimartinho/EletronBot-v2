/*
 * Reading the sensors, with Zephyr's drivers.
 *
 * Their interrupt lines are not wired to the head, so they are asked: the motion sensor
 * every CONFIG_EB_SENSES_PERIOD_MS, and the other one every third time. That takes a
 * tenth of the bus, and each time less than 2 ms, so the servos hardly wait.
 */
#include <math.h>
#include <string.h>

#include <zephyr/device.h>
#include <zephyr/drivers/i2c.h>
#include <zephyr/drivers/sensor.h>
#include <zephyr/drivers/sensor/paj7620.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/byteorder.h>

#include "protocol.h"
#include "sensors.h"
#include "servo_bus.h"
#include "stacks.h"

LOG_MODULE_REGISTER(eb_sensors, CONFIG_EB_LOG_LEVEL);

/* The MPU6050's own filter (register CONFIG, 10 Hz), which the driver leaves off: the servos
 * and knocks on the table shake it faster than a hand. */
#define MPU6050_CONFIG      0x1a
#define MPU6050_DLPF_10HZ   5

#define LOST_AFTER  25          /* so many readings with no answer: it is not there */
#define RETRY       300         /* then ask only once in so many turns */
#define MOVED_MS    500         /* what shakes the robot goes on for a while */

struct chip {
	const struct device *dev;
	const char *name;
	bool awake;             /* it answered at the start */
	bool there;             /* it answers */
	int failures;
};

static struct chip motion = { DEVICE_DT_GET(DT_NODELABEL(imu)), "motion" };
static struct chip hand = { DEVICE_DT_GET(DT_NODELABEL(gesture)), "gesture" };

static struct eb_sensors_view view;
static K_MUTEX_DEFINE(view_lock);
static atomic_t moved_at, seen_at;

EB_STACK_DEFINE(stack, 1536);
static struct k_thread thread;

void eb_sensors_moved(bool seen)
{
	uint32_t now = k_uptime_get_32() | 1;

	atomic_set(&moved_at, now);
	if (seen) {
		atomic_set(&seen_at, now);
	}
}

static bool lately(atomic_t *when, uint32_t now)
{
	uint32_t then = atomic_get(when);

	return then != 0 && now - then < MOVED_MS;
}

static int8_t in_64ths(float g)
{
	return (int8_t)CLAMP(lroundf(g * 64.0f), -128, 127);
}

void eb_sensors_status(uint8_t status[EB_STATUS_BYTES])
{
	k_mutex_lock(&view_lock, K_FOREVER);
	if (!view.gestures) {
		status[EB_STATUS_MISSING_OFF] |= EB_STATUS_NO_GESTURES;
	}
	if (view.motion) {
		for (int i = 0; i < 3; i++) {
			status[EB_STATUS_ACCEL_OFF + i] = in_64ths(view.accel[i]);
		}
		if (view.senses.held) {
			status[EB_STATUS_FLAGS_OFF] |= EB_STATUS_HELD;
		}
	} else {
		status[EB_STATUS_MISSING_OFF] |= EB_STATUS_NO_MOTION;
	}
	status[EB_STATUS_EVENT_OFF] = view.senses.event | view.senses.count << 4;
	k_mutex_unlock(&view_lock);
}

void eb_sensors_get(struct eb_sensors_view *out)
{
	k_mutex_lock(&view_lock, K_FOREVER);
	*out = view;
	k_mutex_unlock(&view_lock);
}

/* Ask a chip for what it has. While it is lost, ask less often. */
static bool fetch(struct chip *chip, uint32_t turn, struct sensor_value *out,
		  enum sensor_channel channel)
{
	bool good;

	if (!chip->awake || (!chip->there && turn % RETRY != 0)) {
		return false;
	}
	eb_servo_bus_lock();
	good = sensor_sample_fetch(chip->dev) == 0;
	eb_servo_bus_unlock();
	good = good && sensor_channel_get(chip->dev, channel, out) == 0;
	if (chip == &motion && good) {
		/* It never measures nothing at all: it lost its power, and sleeps. */
		good = (out[0].val1 | out[0].val2 | out[1].val1 | out[1].val2 |
			out[2].val1 | out[2].val2) != 0;
	}
	if (good) {
		if (!chip->there) {
			LOG_INF("the %s sensor answers again", chip->name);
		}
		chip->failures = 0;
		chip->there = true;
	} else if (chip->there && ++chip->failures >= LOST_AFTER) {
		LOG_WRN("the %s sensor does not answer any more", chip->name);
		chip->there = false;
	}
	return good;
}

/* The board stands upright in the chest, with the chips to the front (1.Hardware/kicad/
 * sensorboard; how it stands, in the CAD model). So the motion sensor's X points to the
 * robot's right, its Y down and its Z forwards. */
static void to_robot(const struct sensor_value v[3], float unit, float out[3])
{
	out[0] = sensor_value_to_float(&v[2]) / unit;
	out[1] = -sensor_value_to_float(&v[0]) / unit;
	out[2] = -sensor_value_to_float(&v[1]) / unit;
}

static enum eb_event read_motion(uint32_t turn)
{
	struct sensor_value accel[3], rate[3];
	enum eb_event event;
	uint32_t now;

	if (!fetch(&motion, turn, accel, SENSOR_CHAN_ACCEL_XYZ)) {
		return EB_EVENT_NONE;
	}
	(void)sensor_channel_get(motion.dev, SENSOR_CHAN_GYRO_XYZ, rate);
	now = k_uptime_get_32();
	k_mutex_lock(&view_lock, K_FOREVER);
	to_robot(accel, 9.80665f, view.accel);
	to_robot(rate, 0.01745329f, view.rate);
	event = eb_senses_body(&view.senses, view.accel, view.rate, now, lately(&moved_at, now));
	k_mutex_unlock(&view_lock);
	return event;
}

static enum eb_event read_hand(uint32_t turn)
{
	struct sensor_value flags;
	enum eb_event event;
	uint32_t now;

	if (!fetch(&hand, turn, &flags, (enum sensor_channel)SENSOR_CHAN_PAJ7620_GESTURES)) {
		return EB_EVENT_NONE;
	}
	now = k_uptime_get_32();
	k_mutex_lock(&view_lock, K_FOREVER);
	event = eb_senses_hand(&view.senses, flags.val1, now, lately(&seen_at, now));
	k_mutex_unlock(&view_lock);
	return event;
}

static void run(void *a, void *b, void *c)
{
	ARG_UNUSED(a);
	ARG_UNUSED(b);
	ARG_UNUSED(c);
	for (uint32_t turn = 0;; turn++) {
		enum eb_event event = read_motion(turn);

		if (event == EB_EVENT_NONE && turn % 3 == 0) {
			event = read_hand(turn);
		}
		if (event != EB_EVENT_NONE) {
			LOG_INF("event %d", event);
		}
		k_mutex_lock(&view_lock, K_FOREVER);
		view.motion = motion.there;
		view.gestures = hand.there;
		k_mutex_unlock(&view_lock);

		k_msleep(CONFIG_EB_SENSES_PERIOD_MS);
	}
}

/* The drivers wait for this (zephyr,deferred-init): at power-up the chest's board may be
 * slower than the head. */
static void wake(struct chip *chip)
{
	int ret;

	eb_servo_bus_lock();
	ret = device_init(chip->dev);
	eb_servo_bus_unlock();
	chip->awake = chip->there = ret == 0;
	if (ret != 0) {
		LOG_WRN("no %s sensor (%d)", chip->name, ret);
	}
}

void eb_sensors_start(void)
{
	const struct i2c_dt_spec chip = I2C_DT_SPEC_GET(DT_NODELABEL(imu));

	wake(&motion);
	wake(&hand);
	if (motion.there) {
		eb_servo_bus_lock();
		(void)i2c_reg_write_byte_dt(&chip, MPU6050_CONFIG, MPU6050_DLPF_10HZ);
		eb_servo_bus_unlock();
	}
	view.motion = motion.there;
	view.gestures = hand.there;
	if (!motion.there && !hand.there) {
		return;                 /* neither: nothing to read */
	}
	k_thread_create(&thread, stack, K_KERNEL_STACK_SIZEOF(stack), run, NULL, NULL, NULL,
			CONFIG_EB_SENSES_PRIORITY, 0, K_NO_WAIT);
	(void)k_thread_name_set(&thread, "sensors");
}
