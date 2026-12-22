/*
 * The original SDK's C functions (AHK_*, from the AutoHotkey build of
 * ElectronBotSDK-LowLevel), with the same signatures, so programs written
 * for it run on this SDK: AutoHotkey scripts with DllCall, ctypes code...
 *
 * Two differences: AHK_Connect() honours $ELECTRONBOT_ROBOT like
 * eb_connect(bot, NULL), and AHK_SetImageSrc_Path() is not here (it needed
 * OpenCV to read the file); read the image and use AHK_SetImageSrc_MatData().
 */
#include <stdbool.h>
#include <stdint.h>

#include "eb_internal.h"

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

void *AHK_New(void)
{
	return eb_new();
}

void AHK_Delete(void *bot)
{
	eb_free(bot);
}

bool AHK_Connect(void *bot)
{
	return eb_connect(bot, NULL) == EB_OK;
}

bool AHK_Disconnect(void *bot)
{
	return eb_disconnect(bot) == EB_OK;
}

bool AHK_Sync(void *bot)
{
	return eb_sync(bot) == EB_OK;
}

void AHK_SetImageSrc_MatData(void *bot, void *image_data)
{
	eb_set_image(bot, image_data);
}

void AHK_SetExtraData(void *bot, uint8_t *data, uint32_t len)
{
	eb_set_extra(bot, data, len);
}

uint8_t *AHK_GetExtraData(void *bot, uint8_t *data)
{
	uint8_t *block;

	if (bot == NULL) {
		return NULL;
	}
	block = eb_compat_rx_block(bot);
	if (data != NULL) {
		eb_get_extra(bot, data);
	}
	return block;
}

void AHK_GetJointAngles(void *bot, float *angles)
{
	eb_get_joints(bot, angles);
}

void AHK_SetJointAngles(void *bot, float j1, float j2, float j3, float j4, float j5, float j6,
			bool enable)
{
	const float angles[EB_JOINT_COUNT] = { j1, j2, j3, j4, j5, j6 };

	eb_set_joints(bot, angles, enable);
}
