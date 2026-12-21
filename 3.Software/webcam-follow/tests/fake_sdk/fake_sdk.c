/*
 * A stand-in for ElectronBotSDK-LowLevel.dll, to test robot.py's ctypes
 * binding without the robot and on any OS. It has the AHK_* functions with
 * the SDK's signatures and keeps what it is given. Like the SDK, it has two
 * frame buffers and swaps them at every sync. The tests build it with the
 * host's C compiler (tests/test_robot_binding.py).
 */
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT __attribute__((visibility("default")))
#endif

#define FRAME_BYTES (240 * 240 * 3)

struct fake {
	bool connected;
	int write;
	uint8_t frame[2][FRAME_BYTES];
	float setpoints[2][6];
	bool enable[2];
	float measured[6];
};

/* What the last sync sent, and counters: kept after AHK_Delete. */
static uint8_t sent_frame[FRAME_BYTES];
static float sent_setpoints[6];
static int sent_enable = -1;
static int syncs;
static int deletes;
static bool connect_answer = true;

EXPORT void *AHK_New(void)
{
	return calloc(1, sizeof(struct fake));
}

EXPORT void AHK_Delete(void *p)
{
	free(p);
	deletes++;
}

EXPORT bool AHK_Connect(void *p)
{
	((struct fake *)p)->connected = connect_answer;
	return connect_answer;
}

EXPORT bool AHK_Disconnect(void *p)
{
	struct fake *f = p;
	bool was = f->connected;

	f->connected = false;
	return was;
}

EXPORT void AHK_SetImageSrc_MatData(void *p, void *data)
{
	struct fake *f = p;

	memcpy(f->frame[f->write], data, FRAME_BYTES);
}

EXPORT void AHK_SetJointAngles(void *p, float j1, float j2, float j3, float j4, float j5,
			       float j6, bool enable)
{
	struct fake *f = p;
	float *s = f->setpoints[f->write];

	s[0] = j1;
	s[1] = j2;
	s[2] = j3;
	s[3] = j4;
	s[4] = j5;
	s[5] = j6;
	f->enable[f->write] = enable;
}

EXPORT bool AHK_Sync(void *p)
{
	struct fake *f = p;
	int i = f->write;

	if (!f->connected) {
		return false;
	}
	f->write = 1 - i;
	memcpy(sent_frame, f->frame[i], FRAME_BYTES);
	memcpy(sent_setpoints, f->setpoints[i], sizeof(sent_setpoints));
	sent_enable = f->enable[i];
	/* The joints get where they were sent at once. */
	memcpy(f->measured, f->setpoints[i], sizeof(f->measured));
	syncs++;
	return true;
}

EXPORT void AHK_GetJointAngles(void *p, float *angles)
{
	memcpy(angles, ((struct fake *)p)->measured, sizeof(((struct fake *)p)->measured));
}

/* For the tests. */
EXPORT const uint8_t *fake_sent_frame(void)
{
	return sent_frame;
}

EXPORT void fake_sent_setpoints(float *out)
{
	memcpy(out, sent_setpoints, sizeof(sent_setpoints));
}

EXPORT int fake_sent_enable(void)
{
	return sent_enable;
}

EXPORT int fake_syncs(void)
{
	return syncs;
}

EXPORT int fake_deletes(void)
{
	return deletes;
}

EXPORT void fake_set_connect_answer(int answer)
{
	connect_answer = answer != 0;
}

EXPORT void fake_reset(void)
{
	memset(sent_frame, 0, sizeof(sent_frame));
	memset(sent_setpoints, 0, sizeof(sent_setpoints));
	sent_enable = -1;
	syncs = 0;
	deletes = 0;
	connect_answer = true;
}
