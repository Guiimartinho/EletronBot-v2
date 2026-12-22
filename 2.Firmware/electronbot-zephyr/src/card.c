/*
 * Reading the card, with Zephyr's FAT file system.
 *
 * Two blocks go round between this file's thread, which fills them, and the display's, which
 * empties them. Each belongs to the reading that asked for it (`turn`), so what is left of
 * the last one is not taken for the next.
 */
#include <ctype.h>
#include <string.h>

#include <ff.h>
#include <zephyr/fs/fs.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/storage/disk_access.h>

#include "card.h"
#include "stacks.h"

LOG_MODULE_REGISTER(eb_card, CONFIG_EB_LOG_LEVEL);

#define DISK        "SD"
#define FOLDER      "/SD:/faces"
#define SUFFIX      ".ebc"
#define LOOK_AGAIN  K_SECONDS(CONFIG_EB_CARD_RETRY_S)

/* The card's controller writes 16 bytes at a time. */
struct block {
	uint8_t data[CONFIG_EB_CARD_BLOCK] __aligned(16);
	size_t len;             /* 0: the end of the file */
	uint32_t turn;
};

static struct block blocks[2];
K_MSGQ_DEFINE(empty, sizeof(struct block *), 2, sizeof(void *));
K_MSGQ_DEFINE(full, sizeof(struct block *), 2, sizeof(void *));
static K_SEM_DEFINE(wake, 0, 1);

/* What to read. */
enum order { ORDER_CLOSE, ORDER_OPEN, ORDER_AGAIN };
struct request {
	uint32_t turn;
	enum order order;
	enum eb_event event;
	uint8_t which;
};
K_MSGQ_DEFINE(requests, sizeof(struct request), 1, 4);

/* For whom reads. */
static uint32_t turn;
static struct block *reading;
static size_t used;

/* For the thread. */
static FATFS fat;
static struct fs_mount_t mount = { .type = FS_FATFS, .fs_data = &fat, .mnt_point = "/SD:" };
static struct eb_card_view view;
static struct fs_file_t file;
static bool open;
static uint32_t file_turn;
static bool telling;            /* the reader has not been told of the file's end */

EB_STACK_DEFINE(stack, CONFIG_EB_CARD_STACK_SIZE);
static struct k_thread thread;

/* ------------------------------------------------------------- for whom reads */

static void ask(enum order order, enum eb_event event, uint8_t which)
{
	const struct request request = { ++turn, order, event, which };

	if (reading != NULL) {
		(void)k_msgq_put(&empty, &reading, K_NO_WAIT);
		reading = NULL;
	}
	k_msgq_purge(&requests);
	(void)k_msgq_put(&requests, &request, K_NO_WAIT);
	k_sem_give(&wake);
}

bool eb_card_open(enum eb_event event, uint32_t any)
{
	uint8_t count = view.clips[event];

	if (count == 0) {
		return false;
	}
	ask(ORDER_OPEN, event, any % count);
	return true;
}

void eb_card_again(void)
{
	ask(ORDER_AGAIN, EB_EVENT_NONE, 0);
}

void eb_card_close(void)
{
	ask(ORDER_CLOSE, EB_EVENT_NONE, 0);
}

const uint8_t *eb_card_data(size_t *len)
{
	*len = 0;
	while (reading == NULL) {
		if (k_msgq_get(&full, &reading, K_NO_WAIT) != 0) {
			return NULL;
		}
		used = 0;
		if (reading->turn != turn) {
			(void)k_msgq_put(&empty, &reading, K_NO_WAIT);
			reading = NULL;
			k_sem_give(&wake);
		}
	}
	*len = reading->len - used;
	return reading->data + used;
}

void eb_card_used(size_t bytes)
{
	used += bytes;
	if (reading != NULL && used >= reading->len && reading->len > 0) {
		(void)k_msgq_put(&empty, &reading, K_NO_WAIT);
		reading = NULL;
		k_sem_give(&wake);
	}
}

void eb_card_get(struct eb_card_view *out)
{
	*out = view;
}

/* ------------------------------------------------------------- the thread */

static bool same_text(const char *a, const char *b, size_t len)
{
	for (size_t i = 0; i < len; i++) {
		if (tolower((unsigned char)a[i]) != b[i]) {
			return false;
		}
	}
	return true;
}

/* What a file of the folder is for: an event, EB_EVENT_NONE for now and then, or -1 if it is
 * not a clip. */
static int purpose(const struct fs_dirent *entry)
{
	size_t len = strlen(entry->name), suffix = strlen(SUFFIX);

	if (entry->type != FS_DIR_ENTRY_FILE || entry->name[0] == '.' || len <= suffix ||
	    !same_text(entry->name + len - suffix, SUFFIX, suffix)) {
		return -1;
	}
	len -= suffix;
	for (int e = EB_EVENT_NONE + 1; e < EB_EVENTS; e++) {
		const char *name = eb_senses_name(e);
		size_t n = strlen(name);

		/* "wave", "wave-2" and "wave 2", but not "waves". */
		if (len >= n && same_text(entry->name, name, n) &&
		    (len == n || (!isalpha((unsigned char)entry->name[n]) && entry->name[n] != '_'))) {
			return e;
		}
	}
	return EB_EVENT_NONE;
}

/* Go through the folder. With `event` >= 0, stop at its clip number `which`, whose name is
 * then in `path`; else count them all. */
static int look_through(int event, int which, char *path, size_t size)
{
	static struct fs_dirent entry;
	struct fs_dir_t folder;
	uint8_t clips[EB_EVENTS] = { 0 };
	int ret;

	fs_dir_t_init(&folder);
	ret = fs_opendir(&folder, FOLDER);
	if (ret != 0) {
		/* A card with no such folder is a card all the same. */
		return ret == -ENOENT && event < 0 ? 0 : ret;
	}
	while ((ret = fs_readdir(&folder, &entry)) == 0 && entry.name[0] != '\0') {
		int is_for = purpose(&entry);

		if (is_for < 0) {
			continue;
		}
		if (is_for == event && clips[is_for] == which) {
			snprintk(path, size, FOLDER "/%s", entry.name);
			(void)fs_closedir(&folder);
			return 0;
		}
		clips[is_for] = MIN(clips[is_for] + 1, UINT8_MAX);
	}
	(void)fs_closedir(&folder);
	if (event >= 0) {
		return ret != 0 ? ret : -ENOENT;
	}
	if (ret == 0) {
		memcpy(view.clips, clips, sizeof(view.clips));
	}
	return ret;
}

static void close_file(void)
{
	if (open) {
		(void)fs_close(&file);
		open = false;
	}
}

/* The next card has to start from nothing. */
static void turn_off(void)
{
	bool whatever_it_does = true;

	(void)disk_access_ioctl(DISK, DISK_IOCTL_CTRL_DEINIT, &whatever_it_does);
}

/* The card is not there any more, or it is not one that can be read. */
static void lose(int why)
{
	LOG_WRN("the card does not answer (%d)", why);
	close_file();
	memset(&view, 0, sizeof(view));
	(void)fs_unmount(&mount);
	turn_off();
}

static void look_for_card(void)
{
	struct fs_statvfs stat;
	int ret = fs_mount(&mount);

	if (ret != 0) {
		/* None, or not a FAT one. The file system leaves the disk half way, and
		 * then no other card would ever start. */
		turn_off();
		return;
	}
	ret = fs_statvfs(mount.mnt_point, &stat);
	if (ret == 0) {
		view.size_kb = (uint32_t)((uint64_t)stat.f_frsize * stat.f_blocks / 1024);
		view.free_kb = (uint32_t)((uint64_t)stat.f_frsize * stat.f_bfree / 1024);
		ret = look_through(-1, 0, NULL, 0);
	}
	if (ret != 0) {
		lose(ret);
		return;
	}
	view.mounted = true;
	LOG_INF("a card of %u MB", view.size_kb / 1024);
}

/* Whether the card is still there. One that was put in its place does not answer either,
 * before it is started. */
static void check_card(void)
{
	struct block *block;

	if (k_msgq_get(&empty, &block, K_NO_WAIT) == 0) {
		int ret = disk_access_read(DISK, block->data, 0, 1);

		(void)k_msgq_put(&empty, &block, K_NO_WAIT);
		if (ret != 0) {
			lose(ret);
		}
	}
}

static void obey(const struct request *request)
{
	static char path[sizeof(FOLDER) + MAX_FILE_NAME + 2];
	struct block *block;
	int ret = 0;

	/* What is left of the last one. */
	while (k_msgq_get(&full, &block, K_NO_WAIT) == 0) {
		(void)k_msgq_put(&empty, &block, K_NO_WAIT);
	}
	file_turn = request->turn;
	telling = request->order != ORDER_CLOSE;
	if (request->order == ORDER_AGAIN && open) {
		ret = fs_seek(&file, 0, FS_SEEK_SET);
	} else {
		close_file();
		if (request->order == ORDER_OPEN && view.mounted) {
			view.read = view.read_us = 0;
			ret = look_through(request->event, request->which, path, sizeof(path));
			if (ret == 0) {
				fs_file_t_init(&file);
				ret = fs_open(&file, path, FS_O_READ);
				open = ret == 0;
			}
		}
	}
	if (ret != 0) {
		lose(ret);
	}
}

/* Fill the blocks that are empty. At the file's end, or if there is no file, an empty one
 * says so. */
static void read_ahead(void)
{
	struct block *block;

	while (telling && k_msgq_get(&empty, &block, K_NO_WAIT) == 0) {
		uint32_t start = k_cycle_get_32();
		ssize_t got = open ? fs_read(&file, block->data, sizeof(block->data)) : 0;

		if (got > 0) {
			view.read += got;
			view.read_us += k_cyc_to_us_near32(k_cycle_get_32() - start);
		} else if (got < 0) {
			lose((int)got);
			got = 0;
		}
		telling = got > 0;
		block->len = (size_t)got;
		block->turn = file_turn;
		(void)k_msgq_put(&full, &block, K_NO_WAIT);
	}
}

static void run(void *a, void *b, void *c)
{
	struct request request;

	ARG_UNUSED(a);
	ARG_UNUSED(b);
	ARG_UNUSED(c);
	for (;;) {
		if (!view.mounted) {
			look_for_card();
		}
		if (k_sem_take(&wake, LOOK_AGAIN) != 0) {
			if (view.mounted) {
				check_card();
			}
			continue;
		}
		if (k_msgq_get(&requests, &request, K_NO_WAIT) == 0) {
			obey(&request);
		}
		read_ahead();
	}
}

void eb_card_start(void)
{
	for (size_t i = 0; i < ARRAY_SIZE(blocks); i++) {
		struct block *block = &blocks[i];

		(void)k_msgq_put(&empty, &block, K_NO_WAIT);
	}
	/* After all the others: a card that does not answer as it should can keep its driver
	 * busy for seconds. */
	k_thread_create(&thread, stack, K_KERNEL_STACK_SIZEOF(stack), run, NULL, NULL, NULL,
			K_LOWEST_APPLICATION_THREAD_PRIO, 0, K_NO_WAIT);
	(void)k_thread_name_set(&thread, "card");
}
