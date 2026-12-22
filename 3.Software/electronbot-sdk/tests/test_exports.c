/*
 * The shared library as programs load it: the eb_* functions and the
 * original SDK's AHK_* functions are exported and work, here against the
 * emulated robot that $ELECTRONBOT_ROBOT picks.
 */
#include <stdbool.h>

#include "electronbot.h"
#include "eb_test.h"

/* The original SDK's functions: no header has them, as in the original. */
EB_API void *AHK_New(void);
EB_API void AHK_Delete(void *bot);
EB_API bool AHK_Connect(void *bot);
EB_API bool AHK_Disconnect(void *bot);
EB_API bool AHK_Sync(void *bot);
EB_API void AHK_SetImageSrc_MatData(void *bot, void *image_data);
EB_API void AHK_SetExtraData(void *bot, uint8_t *data, uint32_t len);
EB_API uint8_t *AHK_GetExtraData(void *bot, uint8_t *data);
EB_API void AHK_GetJointAngles(void *bot, float *angles);
EB_API void AHK_SetJointAngles(void *bot, float j1, float j2, float j3, float j4, float j5,
			       float j6, bool enable);

static unsigned char image[EB_FRAME_BYTES], seen[EB_FRAME_BYTES];

static void test_the_original_functions(void)
{
	float joints[EB_JOINT_COUNT];
	unsigned char raw[EB_EXTRA_BYTES];
	unsigned char marker = 0x42;
	uint8_t *block;
	void *bot = AHK_New();

	CHECK(bot != NULL);
	CHECK(AHK_Connect(bot));
	test_fill_frame(image, sizeof(image), 6);
	AHK_SetImageSrc_MatData(bot, image);
	AHK_SetJointAngles(bot, 1, 2, 3, 4, 5, 6, true);
	CHECK(AHK_Sync(bot));
	CHECK(AHK_Sync(bot));   /* waits for the first frame */
	CHECK_EQ(eb_wait(bot), EB_OK);

	CHECK_EQ(eb_loopback_received(bot, seen, NULL), EB_OK);
	CHECK(memcmp(seen, image, sizeof(seen)) == 0);
	AHK_GetJointAngles(bot, joints);
	CHECK(joints[0] == 1 && joints[1] == 2 && joints[2] == 3 && joints[3] == 4 &&
	      joints[4] == 5 && joints[5] == 6);

	block = AHK_GetExtraData(bot, raw);
	CHECK(block != NULL);
	CHECK(memcmp(block, raw, sizeof(raw)) == 0);
	CHECK_EQ(raw[1], 0x00);
	CHECK_EQ(raw[4], 0x3f);   /* 1.0f, little-endian: 00 00 80 3f */
	CHECK(AHK_GetExtraData(bot, NULL) == block);

	AHK_SetExtraData(bot, &marker, 1);
	CHECK(AHK_Sync(bot));
	CHECK_EQ(eb_wait(bot), EB_OK);
	CHECK_EQ(eb_loopback_received(bot, NULL, raw), EB_OK);
	CHECK_EQ(raw[0], 0x42);

	CHECK(AHK_Disconnect(bot));
	CHECK(!AHK_Disconnect(bot));
	CHECK(!AHK_Sync(bot));
	AHK_Delete(bot);
	CHECK(AHK_GetExtraData(NULL, NULL) == NULL);
}

static void test_the_c_interface(void)
{
	static const uint8_t clip[18] = "EBC1\1\0\1\0\144\0\0\0\144";
	struct eb_clip on_card;
	eb_robot *bot = eb_new();
	int event, major;

	CHECK(eb_version()[0] == '1');
	CHECK_EQ(eb_connect(bot, NULL), EB_OK);
	CHECK(eb_is_connected(bot));
	CHECK_EQ(eb_set_image(bot, image), EB_OK);
	CHECK(eb_send_progress(bot) < 0.0f);
	CHECK_EQ(eb_sync(bot), EB_OK);
	CHECK_EQ(eb_wait(bot), EB_OK);
	CHECK_EQ(eb_frames(bot), 1);
	CHECK_EQ(eb_loopback_notice(bot, EB_EVENT_WAVE), EB_OK);
	CHECK_EQ(eb_sync(bot), EB_OK);
	CHECK_EQ(eb_wait(bot), EB_OK);
	CHECK_EQ(eb_get_senses(bot, &event, NULL, NULL, NULL, NULL), EB_OK);
	CHECK(strcmp(eb_event_name(event), "wave") == 0);
	CHECK_EQ(eb_get_health(bot, NULL, NULL, NULL), EB_OK);
	CHECK_EQ(eb_get_firmware(bot, &major, NULL, NULL), EB_OK);
	CHECK_EQ(major, 3);
	CHECK_EQ(eb_get_card(bot, NULL, NULL), EB_OK);
	CHECK_EQ(eb_send_clip(bot, "wave.ebc", clip, sizeof(clip)), EB_OK);
	CHECK_EQ(eb_list_clips(bot, &on_card, 1), 1);
	CHECK(strcmp(on_card.name, "wave.ebc") == 0 && on_card.event == EB_EVENT_WAVE);
	CHECK_EQ(eb_remove_clip(bot, on_card.name), EB_OK);
	eb_free(bot);
}

int main(void)
{
	test_setenv("ELECTRONBOT_ROBOT", "loopback");
	RUN(test_the_original_functions);
	RUN(test_the_c_interface);
	return test_failures();
}
