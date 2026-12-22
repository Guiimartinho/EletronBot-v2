#include <errno.h>
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/__assert.h>
#include <zephyr/sys/byteorder.h>
#include <zephyr/sys/util.h>

#include "card.h"
#include "messages.h"
#include "protocol.h"
#include "solo.h"
#include "stacks.h"
#include "update.h"
#include "usb_link.h"

LOG_MODULE_REGISTER(eb_messages, CONFIG_EB_LOG_LEVEL);

/* A message, once it is known to be whole. */
struct message {
	uint8_t what;
	uint32_t offset, total;
	const char *name;
	const uint8_t *data;
	size_t size;
};

static const uint8_t *taken;            /* NULL: there is none */
static size_t taken_len;
static K_SEM_DEFINE(waiting, 0, 1);

static uint8_t answer[EB_ANSWER_BYTES];
static size_t answer_len;
static bool restart;                    /* once the host has read it */

EB_STACK_DEFINE(stack, 3072);
static struct k_thread thread;

static void put(int which, uint32_t value)
{
	sys_put_le32(value, &answer[EB_ANSWER_VALUES_OFF + 4 * which]);
}

static enum eb_answer answer_to(int error)
{
	switch (error) {
	case 0:
		return EB_ANSWER_OK;
	case -EINVAL:
		return EB_ANSWER_WRONG;
	case -ENODEV:
		return EB_ANSWER_NO_CARD;
	case -ENOENT:
		return EB_ANSWER_NOT_FOUND;
	case -ENOSPC:
		return EB_ANSWER_FULL;
	case -ENOTSUP:
		return EB_ANSWER_UNKNOWN;
	default:
		return EB_ANSWER_FAILED;
	}
}

static enum eb_answer about(void)
{
	struct eb_card_view card;
	struct eb_update_view update;

	(void)eb_card_look();
	eb_card_get(&card);
	eb_update_get(&update);
	put(0, EB_FIRMWARE_VERSION);
	put(1, (IS_ENABLED(CONFIG_EB_CARD) ? EB_CAN_SHOW_CLIPS : 0) |
	       (IS_ENABLED(CONFIG_EB_UPDATE) ? EB_CAN_UPDATE : 0));
	put(2, card.mounted ? card.size_kb : 0);
	put(3, card.mounted ? card.free_kb : 0);
	put(4, update.build);
	put(5, update.state);
	return EB_ANSWER_OK;
}

static enum eb_answer list(uint32_t first)
{
	uint32_t all = 0;
	size_t used = 0;
	/* Without the last bytes, which run() may need. */
	int here = eb_card_list(first, &answer[EB_ANSWER_HEAD],
				EB_ANSWER_BYTES - 4 - EB_ANSWER_HEAD, &used, &all);

	if (here < 0) {
		return answer_to(here);
	}
	put(0, all);
	put(1, here);
	answer_len = EB_ANSWER_HEAD + used;
	return EB_ANSWER_OK;
}

static bool understand(struct message *m)
{
	m->what = taken[EB_MESSAGE_WHAT_OFF];
	m->offset = sys_get_le32(&taken[EB_MESSAGE_OFFSET_OFF]);
	m->total = sys_get_le32(&taken[EB_MESSAGE_TOTAL_OFF]);
	m->size = sys_get_le32(&taken[EB_MESSAGE_SIZE_OFF]);
	m->name = (const char *)&taken[EB_MESSAGE_NAME_OFF];
	m->data = &taken[EB_MESSAGE_HEAD];
	return memchr(m->name, '\0', EB_MESSAGE_NAME) != NULL && m->size <= taken_len - EB_MESSAGE_HEAD;
}

static enum eb_answer attend(void)
{
	struct message m;

	if (!understand(&m)) {
		return EB_ANSWER_WRONG;
	}
	switch (m.what) {
	case EB_MESSAGE_ABOUT:
		return about();
	case EB_MESSAGE_LIST:
		return list(m.offset);
	case EB_MESSAGE_REMOVE:
		return answer_to(eb_card_remove(m.name));
	case EB_MESSAGE_WRITE:
		return answer_to(eb_card_write(m.name, m.offset, m.total, m.data, m.size));
	case EB_MESSAGE_UPDATE:
		if (m.offset == 0) {
			eb_solo_show(EB_LOOK_ASLEEP);
		}
		return answer_to(eb_update_write(m.offset, m.total, m.data, m.size));
	case EB_MESSAGE_RESTART:
		restart = IS_ENABLED(CONFIG_EB_UPDATE);
		return restart ? EB_ANSWER_OK : EB_ANSWER_UNKNOWN;
	default:
		return EB_ANSWER_UNKNOWN;
	}
}

static void run(void *a, void *b, void *c)
{
	ARG_UNUSED(a);
	ARG_UNUSED(b);
	ARG_UNUSED(c);
	for (;;) {
		enum eb_answer result;

		(void)k_sem_take(&waiting, K_FOREVER);
		memset(answer, 0, sizeof(answer));
		answer_len = 0;
		restart = false;
		result = attend();
		memcpy(answer, EB_ANSWER_MAGIC, 4);
		answer[EB_MESSAGE_WHAT_OFF] = taken[EB_MESSAGE_WHAT_OFF];
		answer[EB_ANSWER_RESULT_OFF] = result;
		memcpy(&answer[EB_MESSAGE_NUMBER_OFF], &taken[EB_MESSAGE_NUMBER_OFF], 2);
		answer_len = MAX(answer_len, EB_ANSWER_LEAST);
		if (answer_len % 64 == 0) {
			answer_len += 4;        /* it ends with a short packet */
		}
		eb_link_answered();
	}
}

void eb_messages_start(void)
{
	/* After all the others, as the card's own thread. */
	k_thread_create(&thread, stack, K_KERNEL_STACK_SIZEOF(stack), run, NULL, NULL, NULL,
			K_LOWEST_APPLICATION_THREAD_PRIO, 0, K_NO_WAIT);
	(void)k_thread_name_set(&thread, "messages");
}

bool eb_messages_take(const uint8_t *data, size_t len)
{
	if (len < EB_MESSAGE_HEAD || memcmp(data, EB_MESSAGE_MAGIC, 4) != 0) {
		return false;
	}
	__ASSERT(taken == NULL, "a message while another has no answer yet");
	taken = data;
	taken_len = len;
	k_sem_give(&waiting);
	return true;
}

const uint8_t *eb_messages_answer(size_t *len)
{
	*len = answer_len;
	taken = NULL;
	return answer;
}

bool eb_messages_answered(void)
{
	/* Messages work both ways, so the next update can come: that ends this one's trial. */
	eb_update_keep();
	return restart;
}
