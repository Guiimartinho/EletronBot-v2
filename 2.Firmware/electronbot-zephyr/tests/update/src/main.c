/*
 * A new firmware on its way to the flash: what the robot takes, what it does not, and when it
 * goes back to the old one. The files come from the tool that makes the real ones
 * (make_firmware.py); the flash and the bootloader are the test's (board.h).
 */
#include <errno.h>
#include <string.h>

#include <zephyr/device.h>
#include <zephyr/dfu/mcuboot.h>
#include <zephyr/drivers/flash/flash_simulator.h>
#include <zephyr/kernel.h>
#include <zephyr/ztest.h>

#include "board.h"
#include "protocol.h"
#include "update.h"
#include "watchdog.h"

static struct file first, second, another;

/* What the firmware did. */
static int restarts;
static int erased, starved;             /* sectors; how many with the watchdog not fed before */
static bool fed;
static int fails_after;                 /* the flash, after so many sectors; -1: never */

void eb_update_restart(void)
{
	restarts++;
}

void eb_watchdog_feed(void)
{
	fed = true;
}

static int erase_sector(const struct device *dev, off_t at)
{
	ARG_UNUSED(dev);
	zassert_true(at >= NEXT && at < NEXT + NEXT_SIZE, "it erased what is not its to erase");
	if (fails_after-- == 0) {
		return -EIO;
	}
	memset(flash() + at, 0xff, SECTOR);
	erased++;
	starved += fed ? 0 : 1;
	fed = false;
	return 0;
}

static struct eb_update_view now(void)
{
	struct eb_update_view v;

	eb_update_get(&v);
	return v;
}

/* Send it in pieces of so many bytes. Returns what the robot says of the last one it got. */
static int send(const struct file *f, size_t piece)
{
	/* Where the firmware gets them, there is something else after them. */
	static uint8_t received[EB_MESSAGE_DATA + 4] __aligned(4);
	int ret = 0;

	for (size_t at = 0; at < f->size && ret == 0; at += piece) {
		size_t size = MIN(piece, f->size - at);

		memset(received, 0x5a, sizeof(received));
		memcpy(received, f->data + at, size);
		ret = eb_update_write(at, f->size, received, size);
	}
	return ret;
}

/* The board starts again. */
static bool restart(void)
{
	bool swapped = bootloader();

	eb_update_start();
	return swapped;
}

/* Nothing of what came is used, and the robot is as it was. */
static void assert_not_taken(void)
{
	zassert_equal(now().state, EB_UPDATE_NONE);
	zassert_equal(mcuboot_swap_type(), BOOT_SWAP_TYPE_NONE);
	zassert_false(restart());
	zassert_equal(now().build, build(&first));
	zassert_mem_equal(flash() + FIRST, first.data, first.size);
}

static void *load_files(void)
{
	static const struct flash_simulator_cb cb = { .erase_unit = erase_sector };

	load(&first, "first");
	load(&second, "second");
	flash_simulator_set_callbacks(DEVICE_DT_GET(DT_NODELABEL(flashcontroller0)), &cb);
	return NULL;
}

/* As after the first time that someone put a firmware in the board. */
static void before(void *fixture)
{
	ARG_UNUSED(fixture);
	memset(flash(), 0xff, NEXT + NEXT_SIZE);
	memcpy(flash() + FIRST, first.data, first.size);
	restarts = erased = starved = 0;
	fails_after = -1;
	fed = false;
	eb_update_start();
	zassert_equal(now().build, build(&first));
	zassert_equal(now().state, EB_UPDATE_NONE);
}

static void after(void *fixture)
{
	ARG_UNUSED(fixture);
	zassert_equal(starved, 0, "%d sectors erased with a watchdog that may be about to end", starved);
	eb_update_keep();               /* no trial goes on */
}

ZTEST(update, test_a_new_firmware)
{
	zassert_ok(send(&second, EB_MESSAGE_DATA));
	zassert_equal(erased, 4);
	zassert_mem_equal(flash() + NEXT + SECTOR, second.data, second.size);
	/* Nothing changes until the restart. */
	zassert_equal(now().state, EB_UPDATE_READY);
	zassert_equal(now().build, build(&first));
	zassert_mem_equal(flash() + FIRST, first.data, first.size);
	zassert_equal(restarts, 0);

	zassert_true(restart());
	zassert_equal(now().state, EB_UPDATE_TRIAL);
	zassert_equal(now().build, build(&second));

	/* A program reads an answer from it. */
	eb_update_keep();
	zassert_equal(now().state, EB_UPDATE_NONE);
	k_sleep(K_SECONDS(2 * CONFIG_EB_TRIAL_S));
	zassert_equal(restarts, 0);
	zassert_false(restart());
	zassert_equal(now().state, EB_UPDATE_NONE);
	zassert_equal(now().build, build(&second));

	/* And the next one, over the old one. */
	load(&another, "small");
	zassert_ok(send(&another, EB_MESSAGE_DATA));
	zassert_true(restart());
	zassert_equal(now().state, EB_UPDATE_TRIAL);
	zassert_equal(now().build, build(&another));
}

ZTEST(update, test_no_program_asks_it_anything)
{
	zassert_ok(send(&second, EB_MESSAGE_DATA));
	zassert_true(restart());
	k_sleep(K_SECONDS(CONFIG_EB_TRIAL_S - 1));
	zassert_equal(restarts, 0);
	k_sleep(K_SECONDS(2));
	zassert_equal(restarts, 1);
	zassert_true(restart());
	zassert_equal(now().state, EB_UPDATE_NONE);
	zassert_equal(now().build, build(&first));
	k_sleep(K_SECONDS(2 * CONFIG_EB_TRIAL_S));
	zassert_equal(restarts, 1);

	/* It may be sent again. */
	zassert_ok(send(&second, EB_MESSAGE_DATA));
	zassert_true(restart());
	zassert_equal(now().build, build(&second));
}

/* The firmware from before is where the next one would go. */
ZTEST(update, test_none_while_one_is_on_trial)
{
	zassert_ok(send(&second, EB_MESSAGE_DATA));
	zassert_true(restart());
	erased = 0;
	zassert_equal(send(&second, EB_MESSAGE_DATA), -EBUSY);
	zassert_equal(eb_update_take(), -EBUSY);
	zassert_equal(erased, 0);
	zassert_mem_equal(flash() + NEXT, first.data, first.size);

	eb_update_keep();
	zassert_ok(send(&second, EB_MESSAGE_DATA));
}

ZTEST(update, test_pieces_of_any_size)
{
	static const size_t sizes[] = { 4, 500, 512, 4096, 40000, EB_MESSAGE_DATA };

	for (int i = 0; i < ARRAY_SIZE(sizes); i++) {
		zassert_ok(send(&second, sizes[i]), "%d", (int)sizes[i]);
		zassert_mem_equal(flash() + NEXT + SECTOR, second.data, second.size);
		zassert_equal(mcuboot_swap_type(), BOOT_SWAP_TYPE_TEST);
	}
	zassert_equal(eb_update_write(0, second.size, second.data, 510), -EINVAL);
}

/* Bytes after the firmware are no harm, however many the last piece has. */
ZTEST(update, test_the_last_piece)
{
	for (size_t more = 1; more <= 5; more++) {
		another = second;
		memset(another.data + another.size, 0xa0 + more, more);
		another.size += more;
		zassert_ok(send(&another, EB_MESSAGE_DATA), "%d", (int)more);
		zassert_mem_equal(flash() + NEXT + SECTOR, another.data, another.size);
		for (size_t i = another.size; i < ROUND_UP(another.size, 4) + 16; i++) {
			zassert_equal(flash()[NEXT + SECTOR + i], 0xff);
		}
	}
}

ZTEST(update, test_the_largest)
{
	load(&another, "largest");
	zassert_equal(another.size, 256 * 1024);
	zassert_ok(send(&another, EB_MESSAGE_DATA));
	zassert_equal(erased, 4);
	zassert_true(restart());
	zassert_equal(now().build, build(&another));
	eb_update_keep();
	before(NULL);

	load(&another, "too_large");
	zassert_equal(another.size, 256 * 1024 + 4);
	zassert_equal(send(&another, EB_MESSAGE_DATA), -EINVAL);
	zassert_equal(erased, 0);
	assert_not_taken();
}

ZTEST(update, test_for_another_board)
{
	load(&another, "for_another");
	zassert_equal(send(&another, EB_MESSAGE_DATA), -EINVAL);
	assert_not_taken();
	load(&another, "for_none");
	zassert_equal(send(&another, EB_MESSAGE_DATA), -EINVAL);
	assert_not_taken();
}

/* One bit of it, anywhere. */
ZTEST(update, test_damaged)
{
	const size_t places[] = {
		0,                      /* what it begins with */
		9, 13, 21,              /* its lengths, its version */
		0x3ff, 0x400, 100000,
		second.size - 41,       /* the board it is for */
		second.size - 40, second.size - 38, second.size - 36, second.size - 34,
		second.size - 32, second.size - 1,
	};

	for (int i = 0; i < ARRAY_SIZE(places); i++) {
		for (int bit = 0; bit < 8; bit++) {
			another = second;
			another.data[places[i]] ^= BIT(bit);
			zassert_equal(send(&another, EB_MESSAGE_DATA), -EINVAL, "byte %d, bit %d",
				      (int)places[i], bit);
			assert_not_taken();
		}
	}
	zassert_ok(send(&second, EB_MESSAGE_DATA));
}

/* Its sum is right, and the sizes that it says are not. */
ZTEST(update, test_wrong_sizes)
{
	static const char *const files[] = { "no_head", "long_head", "long_list" };

	for (int i = 0; i < ARRAY_SIZE(files); i++) {
		load(&another, files[i]);
		zassert_equal(send(&another, EB_MESSAGE_DATA), -EINVAL, "%s", files[i]);
		assert_not_taken();
	}
}

/* It is refused at once, and the one that waits for the restart stays. */
ZTEST(update, test_something_else)
{
	zassert_ok(send(&second, EB_MESSAGE_DATA));
	erased = 0;
	memset(another.data, 0xff, EB_MESSAGE_DATA);
	zassert_equal(eb_update_write(0, second.size, another.data, EB_MESSAGE_DATA), -EINVAL);
	zassert_equal(erased, 0);
	zassert_equal(now().state, EB_UPDATE_READY);
	zassert_true(restart());
	zassert_equal(now().build, build(&second));
}

ZTEST(update, test_not_all_of_it)
{
	static const size_t missing[] = { 1, 4, 32, 40, 60, 64, 1000, 100000 };

	for (int i = 0; i < ARRAY_SIZE(missing); i++) {
		another = second;
		another.size -= missing[i];
		zassert_equal(send(&another, EB_MESSAGE_DATA), -EINVAL, "%d", (int)missing[i]);
		assert_not_taken();
	}
	/* Less than how it begins. */
	another.size = 16;
	zassert_equal(send(&another, EB_MESSAGE_DATA), -EINVAL);
	/* The rest of it is there, from before: that is not what came. */
	zassert_ok(send(&second, EB_MESSAGE_DATA));
	another.size = SECTOR;
	zassert_equal(send(&another, EB_MESSAGE_DATA), -EINVAL);
	zassert_mem_equal(flash() + NEXT + SECTOR, second.data, second.size);
	assert_not_taken();
	/* The cable comes off, and the robot restarts. */
	zassert_ok(eb_update_write(0, second.size, second.data, EB_MESSAGE_DATA));
	assert_not_taken();
	/* What was there before that is no firmware any more. */
	zassert_equal(eb_update_take(), -EINVAL);
}

ZTEST(update, test_pieces_out_of_order)
{
	const uint32_t total = second.size;

	zassert_equal(eb_update_write(4096, total, second.data + 4096, 4096), -EINVAL);
	zassert_ok(eb_update_write(0, total, second.data, 4096));
	zassert_equal(eb_update_write(8192, total, second.data + 8192, 4096), -EINVAL);
	zassert_equal(eb_update_write(4096, total + 4, second.data + 4096, 4096), -EINVAL);
	zassert_equal(eb_update_write(4096, total, second.data + 4096, 0), -EINVAL);
	zassert_equal(eb_update_write(4096, total, second.data + 4096, ROUND_DOWN(total, 4)), -EINVAL);
	zassert_equal(eb_update_write(total + 4, total, second.data, 4), -EINVAL);
	zassert_equal(eb_update_write(UINT32_MAX - 3, total, second.data, 8), -EINVAL);
	/* The right one is still the right one. */
	zassert_ok(eb_update_write(4096, total, second.data + 4096, 4096));
	zassert_equal(eb_update_write(4096, total, second.data + 4096, 4096), -EINVAL);
	assert_not_taken();

	/* From the beginning. */
	zassert_ok(eb_update_write(0, total, second.data, 4096));
	zassert_ok(send(&second, 4096));
	zassert_equal(now().state, EB_UPDATE_READY);
	/* Another one after that: the first does not start in its place. */
	zassert_ok(eb_update_write(0, total, second.data, 4096));
	assert_not_taken();
}

ZTEST(update, test_the_flash_fails)
{
	for (int sector = 0; sector < 4; sector++) {
		fails_after = sector;
		zassert_equal(send(&second, EB_MESSAGE_DATA), -EIO);
		fails_after = -1;
		/* It has to come from the beginning again: not from the fourth piece, which is the
		 * one that needs the third sector. */
		zassert_equal(eb_update_write(3 * EB_MESSAGE_DATA, second.size,
					      second.data + 3 * EB_MESSAGE_DATA, EB_MESSAGE_DATA), -EINVAL);
		assert_not_taken();
	}
	zassert_ok(send(&second, EB_MESSAGE_DATA));
}

/* Someone put it there with a programmer. */
ZTEST(update, test_one_that_is_there)
{
	zassert_equal(eb_update_take(), -EINVAL);
	memcpy(flash() + NEXT + SECTOR, second.data, second.size);
	zassert_ok(eb_update_take());
	zassert_equal(now().state, EB_UPDATE_READY);
	zassert_true(restart());
	zassert_equal(now().build, build(&second));
}

/* The one that runs does not say which board it is for: then it takes no other. */
ZTEST(update, test_it_does_not_know_the_board)
{
	load(&another, "for_none");
	memcpy(flash() + FIRST, another.data, another.size);
	eb_update_start();
	zassert_equal(now().build, build(&another));
	zassert_equal(send(&second, EB_MESSAGE_DATA), -EINVAL);
	zassert_equal(send(&another, EB_MESSAGE_DATA), -EINVAL);

	memset(flash() + FIRST, 0xff, FIRST_SIZE);
	eb_update_start();
	zassert_equal(now().build, 0);
	zassert_equal(send(&second, EB_MESSAGE_DATA), -EINVAL);
}

ZTEST_SUITE(update, NULL, load_files, before, after, NULL);
