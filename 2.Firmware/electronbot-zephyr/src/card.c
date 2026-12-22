/*
 * The card, with Zephyr's FAT file system.
 *
 * Two blocks go round between this file's thread, which fills them, and the display's, which
 * empties them. Each belongs to the reading that asked for it (`turn`), so what is left of
 * the last one is not taken for the next.
 *
 * A clip from the PC is written by the messages' thread (messages.c), under another name
 * until it is whole, so one that does not arrive leaves the old one as it was.
 */
#include <ctype.h>
#include <string.h>

#include <ff.h>
#include <zephyr/fs/fs.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/storage/disk_access.h>
#include <zephyr/sys/byteorder.h>

#include "card.h"
#include "protocol.h"
#include "stacks.h"

LOG_MODULE_REGISTER(eb_card, CONFIG_EB_LOG_LEVEL);

#define DISK        "SD"
#define FOLDER      "/SD:/faces"
#define ARRIVING    FOLDER "/~arriving.tmp"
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

/* For whom uses the file system: this file's thread, and the messages'. */
static K_MUTEX_DEFINE(lock);
static FATFS fat;
static struct fs_mount_t mount = { .type = FS_FATFS, .fs_data = &fat, .mnt_point = "/SD:" };
static struct eb_card_view view;
static struct fs_file_t file;
static bool open;
static uint32_t file_turn;
static bool telling;            /* the reader has not been told of the file's end */
static char path[sizeof(FOLDER) + MAX_FILE_NAME + 2];

/* A clip on its way from the PC. */
static struct {
	bool open;
	struct fs_file_t file;
	char name[EB_MESSAGE_NAME];
	uint32_t at, total;
} arriving;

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

/* ------------------------------------------------------------- the file system */

static bool same_text(const char *a, const char *b, size_t len)
{
	for (size_t i = 0; i < len; i++) {
		if (tolower((unsigned char)a[i]) != b[i]) {
			return false;
		}
	}
	return true;
}

/* What a file of this name is for: an event, EB_EVENT_NONE for now and then, or -1 if it is
 * not a clip. */
static int purpose(const char *file_name)
{
	size_t len = strlen(file_name), suffix = strlen(SUFFIX);

	if (file_name[0] == '.' || len <= suffix ||
	    !same_text(file_name + len - suffix, SUFFIX, suffix)) {
		return -1;
	}
	len -= suffix;
	for (int e = EB_EVENT_NONE + 1; e < EB_EVENTS; e++) {
		const char *name = eb_senses_name(e);
		size_t n = strlen(name);

		/* "wave", "wave-2" and "wave 2", but not "waves". */
		if (len >= n && same_text(file_name, name, n) &&
		    (len == n || (!isalpha((unsigned char)file_name[n]) && file_name[n] != '_'))) {
			return e;
		}
	}
	return EB_EVENT_NONE;
}

/* Show each clip of the folder to `see`, until it returns false. */
static int look_through(bool (*see)(const struct fs_dirent *clip, enum eb_event event, void *arg),
			void *arg)
{
	static struct fs_dirent entry;
	struct fs_dir_t folder;
	bool more = true;
	int ret;

	fs_dir_t_init(&folder);
	ret = fs_opendir(&folder, FOLDER);
	if (ret != 0) {
		/* A card with no such folder is a card all the same. */
		return ret == -ENOENT ? 0 : ret;
	}
	while (more && (ret = fs_readdir(&folder, &entry)) == 0 && entry.name[0] != '\0') {
		int event = purpose(entry.name);

		if (event >= 0 && entry.type == FS_DIR_ENTRY_FILE) {
			more = see(&entry, event, arg);
		}
	}
	(void)fs_closedir(&folder);
	return ret;
}

static bool count(const struct fs_dirent *clip, enum eb_event event, void *arg)
{
	uint8_t *clips = arg;

	ARG_UNUSED(clip);
	clips[event] = MIN(clips[event] + 1, UINT8_MAX);
	return true;
}

struct search {
	enum eb_event event;
	int which;
	bool found;             /* and its name is in `path` */
};

static bool find(const struct fs_dirent *clip, enum eb_event event, void *arg)
{
	struct search *s = arg;

	if (event != s->event || s->which-- > 0) {
		return true;
	}
	snprintk(path, sizeof(path), FOLDER "/%s", clip->name);
	s->found = true;
	return false;
}

/* What there is on the card. */
static int take_stock(void)
{
	uint8_t clips[EB_EVENTS] = { 0 };
	struct fs_statvfs stat;
	int ret = fs_statvfs(mount.mnt_point, &stat);

	if (ret == 0) {
		view.size_kb = (uint32_t)((uint64_t)stat.f_frsize * stat.f_blocks / 1024);
		view.free_kb = (uint32_t)((uint64_t)stat.f_frsize * stat.f_bfree / 1024);
		ret = look_through(count, clips);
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

static void forget_arriving(void)
{
	if (arriving.open) {
		(void)fs_close(&arriving.file);
		arriving.open = false;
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
	forget_arriving();
	memset(&view, 0, sizeof(view));
	(void)fs_unmount(&mount);
	turn_off();
}

static void look_for_card(void)
{
	int ret = fs_mount(&mount);

	if (ret != 0) {
		/* None, or not a FAT one. The file system leaves the disk half way, and
		 * then no other card would ever start. */
		turn_off();
		return;
	}
	ret = take_stock();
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

/* ------------------------------------------------------------- the thread */

static void obey(const struct request *request)
{
	struct search search = { request->event, request->which };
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
			ret = look_through(find, &search);
			if (search.found) {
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
	ARG_UNUSED(a);
	ARG_UNUSED(b);
	ARG_UNUSED(c);
	for (;;) {
		struct request request;
		bool woken;

		(void)eb_card_look();
		woken = k_sem_take(&wake, LOOK_AGAIN) == 0;
		(void)k_mutex_lock(&lock, K_FOREVER);
		if (woken) {
			if (k_msgq_get(&requests, &request, K_NO_WAIT) == 0) {
				obey(&request);
			}
			read_ahead();
		} else if (view.mounted) {
			check_card();
		}
		(void)k_mutex_unlock(&lock);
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

/* ------------------------------------------------------------- for the PC */

bool eb_card_look(void)
{
	(void)k_mutex_lock(&lock, K_FOREVER);
	if (!view.mounted) {
		look_for_card();
	}
	(void)k_mutex_unlock(&lock);
	return view.mounted;
}

/* Whether there is a card now. The last one may have been taken out, or swapped. */
static bool ready(void)
{
	if (view.mounted) {
		check_card();
	}
	return eb_card_look();
}

/* An error of the card itself is the end of it. */
static int judge(int ret)
{
	if (ret == -EIO) {
		lose(ret);
	}
	return ret;
}

struct listing {
	uint8_t *out;
	size_t room, used;
	uint32_t first, all;
	int here;
	bool full;
};

static bool list(const struct fs_dirent *clip, enum eb_event event, void *arg)
{
	struct listing *l = arg;
	size_t len = strlen(clip->name);
	uint8_t *out = l->out + l->used;

	if (l->all++ < l->first || l->full) {
		return true;
	}
	if (l->used + EB_ENTRY_NAME_OFF + len > l->room) {
		l->full = true;
		return true;
	}
	sys_put_le32(clip->size, out);
	out[EB_ENTRY_EVENT_OFF] = event;
	out[EB_ENTRY_LENGTH_OFF] = len;
	memcpy(out + EB_ENTRY_NAME_OFF, clip->name, len);
	l->used += EB_ENTRY_NAME_OFF + len;
	l->here++;
	return true;
}

int eb_card_list(uint32_t first, uint8_t *out, size_t room, size_t *used, uint32_t *all)
{
	struct listing l = { .out = out, .room = room, .first = first };
	int ret = -ENODEV;

	(void)k_mutex_lock(&lock, K_FOREVER);
	if (ready()) {
		ret = judge(look_through(list, &l));
	}
	(void)k_mutex_unlock(&lock);
	*used = l.used;
	*all = l.all;
	return ret != 0 ? ret : l.here;
}

int eb_card_remove(const char *name)
{
	int ret = -ENODEV;

	if (purpose(name) < 0 || strpbrk(name, "/\\:") != NULL) {
		return -EINVAL;
	}
	(void)k_mutex_lock(&lock, K_FOREVER);
	if (ready()) {
		close_file();           /* it may be this one */
		snprintk(path, sizeof(path), FOLDER "/%s", name);
		ret = fs_unlink(path);
		if (ret == 0) {
			ret = take_stock();
		}
		ret = judge(ret);
	}
	(void)k_mutex_unlock(&lock);
	return ret;
}

/* A name that any computer can read, too. */
static bool good_name(const char *name)
{
	if (purpose(name) < 0 || strlen(name) >= EB_MESSAGE_NAME || name[0] == ' ') {
		return false;
	}
	for (const char *c = name; *c != '\0'; c++) {
		if (!isalnum((unsigned char)*c) && strchr(" _-.()", *c) == NULL) {
			return false;
		}
	}
	return true;
}

static int begin_arriving(const char *name, uint32_t total)
{
	int ret;

	forget_arriving();
	if (!ready()) {
		return -ENODEV;
	}
	ret = fs_mkdir(FOLDER);
	if (ret == 0 || ret == -EEXIST) {
		/* What is left of one that did not arrive. */
		ret = fs_unlink(ARRIVING);
	}
	if (ret == 0 || ret == -ENOENT) {
		ret = take_stock();
	}
	if (ret == 0 && total / 1024 >= view.free_kb) {
		return -ENOSPC;
	}
	if (ret == 0) {
		fs_file_t_init(&arriving.file);
		ret = fs_open(&arriving.file, ARRIVING, FS_O_CREATE | FS_O_WRITE);
		arriving.open = ret == 0;
	}
	strcpy(arriving.name, name);
	arriving.at = 0;
	arriving.total = total;
	return ret == -EACCES ? -ENOSPC : ret;  /* no room for its name */
}

static int end_arriving(void)
{
	int ret = fs_close(&arriving.file);

	arriving.open = false;
	if (ret == 0) {
		close_file();           /* it may be the one that this one takes the place of */
		snprintk(path, sizeof(path), FOLDER "/%s", arriving.name);
		ret = fs_rename(ARRIVING, path);
	}
	return ret != 0 ? ret : take_stock();
}

static int write_piece(const char *name, uint32_t offset, uint32_t total, const uint8_t *data,
		       size_t size)
{
	ssize_t written;

	if (offset == 0) {
		int ret = begin_arriving(name, total);

		if (ret != 0) {
			return ret;
		}
	} else if (!arriving.open || offset != arriving.at || total != arriving.total ||
		   strcmp(name, arriving.name) != 0) {
		return -EINVAL;
	}
	written = fs_write(&arriving.file, data, size);
	if (written < 0) {
		return (int)written;
	}
	if ((size_t)written < size) {
		forget_arriving();
		(void)fs_unlink(ARRIVING);
		return -ENOSPC;
	}
	arriving.at += size;
	return arriving.at < total ? 0 : end_arriving();
}

int eb_card_write(const char *name, uint32_t offset, uint32_t total, const uint8_t *data, size_t size)
{
	int ret;

	if (!good_name(name) || size == 0 || offset > total || size > total - offset) {
		return -EINVAL;
	}
	(void)k_mutex_lock(&lock, K_FOREVER);
	ret = judge(write_piece(name, offset, total, data, size));
	(void)k_mutex_unlock(&lock);
	return ret;
}

#ifdef CONFIG_EB_SHELL

/* A block of the test's file: numbers that do not repeat. */
static void fill(uint8_t *data, uint32_t block)
{
	uint32_t number = block * CONFIG_EB_CARD_BLOCK + 1;

	for (size_t i = 0; i < CONFIG_EB_CARD_BLOCK; i += 4) {
		number = number * 1664525U + 1013904223U;
		sys_put_le32(number, &data[i]);
	}
}

static int test_file(uint8_t *data, uint32_t *write_us, uint32_t *read_us)
{
	const uint32_t blocks = EB_CARD_TEST_KB * 1024 / CONFIG_EB_CARD_BLOCK;
	int ret = 0;

	*write_us = *read_us = 0;
	for (uint32_t i = 0; i < 2 * blocks && ret == 0; i++) {
		bool reading = i >= blocks;
		uint32_t start, us;
		ssize_t done;

		if (i == 0 || i == blocks) {
			forget_arriving();
			fs_file_t_init(&arriving.file);
			ret = fs_open(&arriving.file, ARRIVING,
				      reading ? FS_O_READ : FS_O_CREATE | FS_O_WRITE);
			arriving.open = ret == 0;
			if (ret != 0) {
				break;
			}
		}
		if (!reading) {
			fill(data, i);
		}
		start = k_cycle_get_32();
		done = reading ? fs_read(&arriving.file, data, CONFIG_EB_CARD_BLOCK) :
				 fs_write(&arriving.file, data, CONFIG_EB_CARD_BLOCK);
		us = k_cyc_to_us_near32(k_cycle_get_32() - start);
		*(reading ? read_us : write_us) += us;
		if (done != CONFIG_EB_CARD_BLOCK) {
			ret = done < 0 ? (int)done : -ENOSPC;
		} else if (reading) {
			uint32_t number = (i - blocks) * CONFIG_EB_CARD_BLOCK + 1;

			for (size_t at = 0; at < CONFIG_EB_CARD_BLOCK; at += 4) {
				number = number * 1664525U + 1013904223U;
				if (sys_get_le32(&data[at]) != number) {
					ret = -EILSEQ;
				}
			}
		}
	}
	forget_arriving();
	return ret;
}

int eb_card_test(uint32_t *write_us, uint32_t *read_us)
{
	struct block *block;
	int ret = -ENODEV;

	(void)k_mutex_lock(&lock, K_FOREVER);
	forget_arriving();
	if (ready()) {
		ret = fs_mkdir(FOLDER);
		if (ret == 0 || ret == -EEXIST) {
			ret = k_msgq_get(&empty, &block, K_NO_WAIT);
		}
		if (ret == 0) {
			ret = test_file(block->data, write_us, read_us);
			(void)k_msgq_put(&empty, &block, K_NO_WAIT);
			(void)fs_unlink(ARRIVING);
		}
		ret = judge(ret);
	}
	(void)k_mutex_unlock(&lock);
	return ret;
}

#endif
