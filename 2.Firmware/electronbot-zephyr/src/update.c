#include <string.h>

#include <bootutil/image.h>
#include <tinycrypt/constants.h>
#include <tinycrypt/sha256.h>

#include <zephyr/dfu/mcuboot.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/logging/log_ctrl.h>
#include <zephyr/storage/flash_map.h>
#include <zephyr/sys/byteorder.h>
#include <zephyr/sys/reboot.h>
#include <zephyr/sys/util.h>

#include "update.h"
#include "watchdog.h"

LOG_MODULE_REGISTER(eb_update, CONFIG_EB_LOG_LEVEL);

#define FLASH_NODE  DT_GPARENT(DT_NODELABEL(slot1_partition))
#define SECTOR      DT_PROP(FLASH_NODE, erase_block_size)
#define WORD        DT_PROP(FLASH_NODE, write_block_size)

/* The bootloader wants the next firmware from the second sector of its place on, to have one
 * free when it swaps them; and it keeps its notes in the last sector of both places. */
#define FIRST_SIZE  PARTITION_SIZE(slot0_partition)
#define NEXT_SIZE   PARTITION_SIZE(slot1_partition)
#define NEXT_AT     SECTOR
#define NEXT_NOTES  (NEXT_SIZE - SECTOR)
#define MOST        (MIN(FIRST_SIZE, NEXT_SIZE - NEXT_AT) - SECTOR)

/* What a firmware says of itself (MCUboot's docs/design.md). */
struct image {
	size_t hashed;                          /* its SHA-256 is of this many bytes */
	uint8_t sha[TC_SHA256_DIGEST_SIZE];
	uint8_t board[16];                      /* which it is for: EB_UPDATE_BOARD */
	struct image_version version;
};

static const struct flash_area *const running = PARTITION(slot0_partition);
static const struct flash_area *const next = PARTITION(slot1_partition);

static struct eb_update_view view;
static uint8_t board[16];                       /* of the one that runs */

/* The one that is on its way. */
static struct {
	uint32_t total;                         /* 0: none is */
	uint32_t arrived, erased;
} coming;

static void give_up(struct k_work *work)
{
	ARG_UNUSED(work);
	LOG_WRN("no program asked this firmware anything: back to the old one");
	eb_update_restart();
}

static K_WORK_DELAYABLE_DEFINE(trial, give_up);

/* One of the two lists that follow the firmware. Returns where it ends, 0 if it is no list. */
static size_t read_list(const struct flash_area *place, size_t start, size_t at, size_t end,
			uint16_t magic, struct image *out, int *found)
{
	struct image_tlv_info info;
	struct image_tlv item;
	size_t stop;

	if (end - at < sizeof(info) || flash_area_read(place, start + at, &info, sizeof(info)) != 0 ||
	    info.it_magic != magic || info.it_tlv_tot > end - at) {
		return 0;
	}
	stop = at + info.it_tlv_tot;
	for (at += sizeof(info); at + sizeof(item) <= stop; at += item.it_len) {
		if (flash_area_read(place, start + at, &item, sizeof(item)) != 0) {
			return 0;
		}
		at += sizeof(item);
		if (item.it_len > stop - at) {
			return 0;
		}
		if (item.it_type == IMAGE_TLV_SHA256 && item.it_len == sizeof(out->sha)) {
			*found |= flash_area_read(place, start + at, out->sha, item.it_len) == 0 ? 1 : 0;
		} else if (item.it_type == IMAGE_TLV_UUID_CID && item.it_len == sizeof(out->board)) {
			*found |= flash_area_read(place, start + at, out->board, item.it_len) == 0 ? 2 : 0;
		}
	}
	return stop;
}

/* The firmware that begins at `start` and has `end` bytes at most. False: it is none. */
static bool read_image(const struct flash_area *place, size_t start, size_t end, struct image *out)
{
	struct image_header head;
	size_t at;
	int found = 0;

	if (end < sizeof(head) || flash_area_read(place, start, &head, sizeof(head)) != 0 ||
	    head.ih_magic != IMAGE_MAGIC || head.ih_hdr_size < sizeof(head) ||
	    head.ih_hdr_size > end || head.ih_img_size > end - head.ih_hdr_size) {
		return false;
	}
	out->version = head.ih_ver;
	at = head.ih_hdr_size + head.ih_img_size;
	out->hashed = at + head.ih_protect_tlv_size;
	if (head.ih_protect_tlv_size != 0) {
		at = read_list(place, start, at, end, IMAGE_TLV_PROT_INFO_MAGIC, out, &found);
	}
	return at == out->hashed &&
	       read_list(place, start, at, end, IMAGE_TLV_INFO_MAGIC, out, &found) != 0 && found == 3;
}

/* Whether it is as it was when it was made. */
static bool is_whole(const struct flash_area *place, size_t start, const struct image *image)
{
	struct tc_sha256_state_struct sha;
	uint8_t some[256], digest[TC_SHA256_DIGEST_SIZE];

	(void)tc_sha256_init(&sha);
	for (size_t at = 0; at < image->hashed; at += sizeof(some)) {
		size_t size = MIN(sizeof(some), image->hashed - at);

		if (flash_area_read(place, start + at, some, size) != 0) {
			return false;
		}
		(void)tc_sha256_update(&sha, some, size);
	}
	(void)tc_sha256_final(digest, &sha);
	return memcmp(digest, image->sha, sizeof(digest)) == 0;
}

static int erase(size_t at)
{
	/* The processor stops until it is done, longer than the watchdog may have left. */
	eb_watchdog_feed();
	return flash_area_erase(next, at, SECTOR);
}

/* Have the bootloader use the one in the second place, of `size` bytes at most. */
static int take(size_t size)
{
	struct image image = { 0 };
	int ret;

	if (!read_image(next, NEXT_AT, size, &image)) {
		LOG_WRN("that is not a firmware");
		return -EINVAL;
	}
	if (memcmp(image.board, board, sizeof(board)) != 0) {
		LOG_WRN("that is a firmware for another board");
		return -EINVAL;
	}
	if (!is_whole(next, NEXT_AT, &image)) {
		LOG_WRN("that firmware is damaged");
		return -EINVAL;
	}
	/* The last swap left the old one in the first sector, where the bootloader wants nothing:
	 * it would take none. */
	ret = erase(0);
	if (ret == 0) {
		ret = boot_request_upgrade(BOOT_UPGRADE_TEST);
	}
	if (ret != 0) {
		LOG_ERR("cannot tell the bootloader (%d)", ret);
		return -EIO;
	}
	view.state = EB_UPDATE_READY;
	LOG_INF("firmware %u.%u.%u starts with the next restart", image.version.iv_major,
		image.version.iv_minor, image.version.iv_revision);
	return 0;
}

static int begin(uint32_t total, const uint8_t *data, size_t size)
{
	int ret;

	coming.total = 0;
	if (view.state == EB_UPDATE_TRIAL) {
		return -EBUSY;                  /* the old one is there */
	}
	if (size < sizeof(uint32_t) || sys_get_le32(data) != IMAGE_MAGIC || total > MOST) {
		return -EINVAL;
	}
	LOG_INF("a new firmware is coming: %u bytes", total);
	/* First of all the bootloader's notes, so that it does not take half of one. */
	ret = erase(NEXT_NOTES);
	if (ret == 0) {
		view.state = EB_UPDATE_NONE;
		coming.total = total;
		coming.arrived = coming.erased = 0;
	}
	return ret;
}

static int put(const uint8_t *data, size_t size)
{
	size_t at = NEXT_AT + coming.arrived;
	size_t words = ROUND_DOWN(size, WORD);
	int ret = 0;

	while (ret == 0 && coming.erased < coming.arrived + size) {
		ret = erase(NEXT_AT + coming.erased);
		coming.erased += SECTOR;
	}
	if (ret == 0 && words > 0) {
		ret = flash_area_write(next, at, data, words);
	}
	if (ret == 0 && words < size) {
		uint8_t last[WORD];

		memset(last, flash_area_erased_val(next), sizeof(last));
		memcpy(last, data + words, size - words);
		ret = flash_area_write(next, at + words, last, sizeof(last));
	}
	return ret;
}

int eb_update_write(uint32_t offset, uint32_t total, const uint8_t *data, size_t size)
{
	int ret = 0;

	if (size == 0 || offset > total || size > total - offset ||
	    (size % WORD != 0 && offset + size != total)) {
		return -EINVAL;
	}
	if (offset == 0) {
		ret = begin(total, data, size);
	} else if (total != coming.total || offset != coming.arrived) {
		return -EINVAL;
	}
	if (ret == 0) {
		ret = put(data, size);
	}
	if (ret != 0) {
		coming.total = 0;
		return ret;
	}
	coming.arrived += size;
	if (coming.arrived < total) {
		return 0;
	}
	coming.total = 0;
	return take(total);
}

int eb_update_take(void)
{
	return view.state == EB_UPDATE_TRIAL ? -EBUSY : take(MOST);
}

void eb_update_keep(void)
{
	if (view.state != EB_UPDATE_TRIAL) {
		return;
	}
	if (boot_write_img_confirmed() != 0) {
		LOG_ERR("cannot tell the bootloader");
		return;
	}
	(void)k_work_cancel_delayable(&trial);
	view.state = EB_UPDATE_NONE;
	LOG_INF("the new firmware works: it stays");
}

/* Weak: the tests have their own. */
void __weak eb_update_restart(void)
{
	LOG_INF("restarting");
	LOG_PANIC();
	sys_reboot(SYS_REBOOT_COLD);
}

void eb_update_get(struct eb_update_view *out)
{
	*out = view;
}

void eb_update_start(void)
{
	struct image image = { 0 };

	(void)read_image(running, 0, FIRST_SIZE, &image);
	view.build = sys_get_be32(image.sha);
	memcpy(board, image.board, sizeof(board));
	/* What the bootloader would do now says how this one came to run. */
	view.state = mcuboot_swap_type() == BOOT_SWAP_TYPE_REVERT ? EB_UPDATE_TRIAL : EB_UPDATE_NONE;
	if (view.state == EB_UPDATE_TRIAL) {
		LOG_INF("a new firmware, on trial for %d s", CONFIG_EB_TRIAL_S);
		(void)k_work_schedule(&trial, K_SECONDS(CONFIG_EB_TRIAL_S));
	}
}
