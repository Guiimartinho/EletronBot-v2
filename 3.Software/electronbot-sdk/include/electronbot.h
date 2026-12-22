/*
 * ElectronBot host SDK: the robot's display and joints over USB, from
 * Windows, Linux or macOS (libusb-1.0). A plain C interface, so any
 * language can call it: C and C++, Python (ctypes), C#, AutoHotkey...
 *
 * One eb_sync() sends one frame: a 240x240 RGB image for the round display
 * and the six joint set-points. The robot answers with the six measured
 * joint angles. eb_sync() returns at once and the frame goes out from a
 * background thread; the next eb_sync() waits for it.
 *
 * The image and the set-points stay as they were set until they are set
 * again: a face set once shows in every frame. (The original SDK swapped
 * two buffers at every Sync(), so an image set once alternated with black.)
 *
 * The wire protocol is the original one, byte for byte, so this SDK also
 * drives a robot that still runs the original firmware.
 *
 *     eb_robot *bot = eb_new();
 *     if (eb_connect(bot, NULL) != EB_OK)
 *         printf("%s\n", eb_last_error(bot));
 *     eb_set_image(bot, rgb);                  // 240*240*3 bytes, RGB
 *     eb_set_joints(bot, angles, 1);           // degrees, motors on
 *     eb_sync(bot);
 *     eb_get_joints(bot, measured);            // after the frame went out
 *     eb_free(bot);                            // waits, then disconnects
 */
#ifndef ELECTRONBOT_H_
#define ELECTRONBOT_H_

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#if defined(_WIN32) && !defined(EB_STATIC)
#  if defined(EB_BUILDING_DLL)
#    define EB_API __declspec(dllexport)
#  else
#    define EB_API __declspec(dllimport)
#  endif
#elif defined(__GNUC__) && !defined(EB_STATIC)
#  define EB_API __attribute__((visibility("default")))
#else
#  define EB_API
#endif

/* The display: 240 x 240 pixels, 3 bytes each (R, G, B), row by row. */
#define EB_LCD_WIDTH    240
#define EB_LCD_HEIGHT   240
#define EB_FRAME_BYTES  (EB_LCD_WIDTH * EB_LCD_HEIGHT * 3)

/* Joints, in degrees, as the firmware numbers them (the robot's own left and
 * right), with the ranges it moves them in: j1 head pitch (-15 to 15), j2 left
 * arm roll (0 to 30), j3 left arm pitch (-20 to 180), j4 right arm roll (0 to
 * 30), j5 right arm pitch (-20 to 180), j6 body yaw (-90 to 90). The firmware
 * ignores a set-point outside its joint's range: that joint stays put. */
#define EB_JOINT_COUNT  6

/* The 32-byte block that rides with every frame (both ways). */
#define EB_EXTRA_BYTES  32

/* The robot's USB identity (the original firmware's too). */
#define EB_USB_VID      0x1001
#define EB_USB_PID      0x8023

enum eb_result {
	EB_OK = 0,
	EB_ERR_INVALID = -1,        /* a bad argument */
	EB_ERR_NO_MEMORY = -2,
	EB_ERR_NOT_FOUND = -3,      /* no robot on USB */
	EB_ERR_ACCESS = -4,         /* found, but not allowed to open it (Linux: udev rule) */
	EB_ERR_BUSY = -5,           /* another program has it open */
	EB_ERR_DRIVER = -6,         /* found, but its driver is not usable (Windows: not WinUSB) */
	EB_ERR_TIMEOUT = -7,        /* the robot stopped answering */
	EB_ERR_IO = -8,             /* a transfer failed or the robot answered out of turn */
	EB_ERR_DISCONNECTED = -9,   /* the robot went away */
	EB_ERR_NOT_CONNECTED = -10, /* no eb_connect(), or the robot went away earlier */
	EB_ERR_NOT_SUPPORTED = -11, /* this build, or the robot's firmware, cannot do that */
	EB_ERR_NO_CARD = -12,       /* no microSD card in the robot, or not a FAT32 one */
	EB_ERR_NO_CLIP = -13,       /* the card has no such clip */
	EB_ERR_CARD_FULL = -14,
	EB_ERR_CARD = -15,          /* the card failed */
	EB_ERR_FIRMWARE = -16,      /* the robot kept the firmware it had */
};

typedef struct eb_robot eb_robot;

/* The SDK's version, as "MAJOR.MINOR.PATCH". */
EB_API const char *eb_version(void);

/* A short English description of a result code. */
EB_API const char *eb_strerror(int result);

/* A robot handle, not connected yet; NULL if out of memory. */
EB_API eb_robot *eb_new(void);

/* Wait for the frame in flight, disconnect and free the handle. */
EB_API void eb_free(eb_robot *bot);

/*
 * Open the robot. `where` says which one:
 *   NULL or ""     $ELECTRONBOT_ROBOT if it is set, else "usb"
 *   "usb"          the first robot on USB (VID 0x1001, PID 0x8023)
 *   "usb:VVVV:PPPP" the first USB device with this VID and PID (hex)
 *   "loopback"     a robot emulated inside this process: no hardware
 * On failure, eb_last_error() says what to do about it.
 */
EB_API int eb_connect(eb_robot *bot, const char *where);

/* Wait for the frame in flight and close the robot. EB_ERR_NOT_CONNECTED
 * if nothing was open. Another thread's eb_send_clip() or eb_update() ends
 * here, with that error too, and the card stays as it was. */
EB_API int eb_disconnect(eb_robot *bot);

/* 1 while the robot is open and answering, else 0. */
EB_API int eb_is_connected(const eb_robot *bot);

/* What the last failed eb_connect() or frame found out, in words; "" if
 * nothing failed. Valid until the next call on this handle. */
EB_API const char *eb_last_error(const eb_robot *bot);

/* The image for the next frames: EB_FRAME_BYTES bytes, RGB, row by row.
 * The SDK copies it before returning. */
EB_API int eb_set_image(eb_robot *bot, const uint8_t *rgb);

/* The joint set-points for the next frames, in degrees; `enable` switches
 * the servo motors on (non-zero) or off. */
EB_API int eb_set_joints(eb_robot *bot, const float angles[EB_JOINT_COUNT], int enable);

/* How long the robot holds its pose with no frames coming, because this
 * program ended or hung: `seconds`, up to 25.5, in steps of 0.1; 0 for ever.
 * After that the joints go to the middle and the motors go off, until the
 * next frame. Without this call the robot decides (30 s). For this project's
 * firmware: the original one always holds the pose. */
EB_API int eb_set_hold(eb_robot *bot, float seconds);

/* What the robot says of its joints, as of the last frame sent: a bit per
 * joint, j1 in bit 0. Each pointer may be NULL.
 *   blocked  something is in the way, and the joint gave up
 *   missing  the joint's servo does not answer
 *   parked   1 if the robot had gone to rest (eb_set_hold())
 * EB_ERR_NOT_SUPPORTED before the first frame, and with the original
 * firmware, which says nothing of this. */
EB_API int eb_get_health(eb_robot *bot, int *blocked, int *missing, int *parked);

/* What the robot notices with the sensors in its chest. */
enum eb_event {
	EB_EVENT_NONE = 0,          /* nothing yet */
	/* A hand in front of it. Left and right are those of who stands there. */
	EB_EVENT_UP = 1,
	EB_EVENT_DOWN = 2,
	EB_EVENT_LEFT = 3,
	EB_EVENT_RIGHT = 4,
	EB_EVENT_NEAR = 5,
	EB_EVENT_AWAY = 6,
	EB_EVENT_CLOCKWISE = 7,
	EB_EVENT_COUNTERCLOCKWISE = 8,
	EB_EVENT_WAVE = 9,
	/* The whole robot. */
	EB_EVENT_PICKED_UP = 10,
	EB_EVENT_PUT_DOWN = 11,
	EB_EVENT_SHAKEN = 12,
};

/* The two sensors, for `sensors` below. */
#define EB_SENSOR_GESTURES  1
#define EB_SENSOR_MOTION    2

/* What the robot noticed, as of the last frame sent. Each pointer may be NULL.
 *   event    the last thing (enum eb_event)
 *   count    one more with each, from 15 back to 0: when it changes, there is
 *            something new, maybe the same thing again
 *   held     1 while somebody has the robot in their hands
 *   accel    the acceleration in g: forwards, to the robot's left, and up;
 *            0, 0, 1 when it stands still
 *   sensors  which of them answer: EB_SENSOR_GESTURES, EB_SENSOR_MOTION
 * EB_ERR_NOT_SUPPORTED as eb_get_health(). */
EB_API int eb_get_senses(eb_robot *bot, int *event, int *count, int *held, float accel[3],
			 int *sensors);

/* The name of an event, such as "wave" or "picked_up"; "" for no event. */
EB_API const char *eb_event_name(int event);

/*
 * The robot's firmware, and the microSD card in its head. The clips on it are
 * what the robot shows by itself while no program sends it frames; ebclip.py
 * makes them from pictures, GIFs and videos.
 *
 * Each of these calls waits for the robot's answer, and may be made while
 * another thread sends frames: they take turns. With a robot that runs the
 * original firmware, or one before 3.1, they return EB_ERR_NOT_SUPPORTED.
 */

/* The version of the robot's firmware. Each pointer may be NULL. */
EB_API int eb_get_firmware(eb_robot *bot, int *major, int *minor, int *patch);

/* The card's size and what is free of it, in KB. Each pointer may be NULL. */
EB_API int eb_get_card(eb_robot *bot, uint32_t *size_kb, uint32_t *free_kb);

/* Room for a clip's name, with the zero at its end. */
#define EB_CLIP_NAME  64

struct eb_clip {
	char name[EB_CLIP_NAME];
	uint32_t size;              /* bytes */
	int32_t event;              /* what it answers to (enum eb_event); 0: it is for now and then */
};

/* The clips on the card: `clips` gets the first `room` of them. Returns how
 * many there are, or an error, which is negative. */
EB_API int eb_list_clips(eb_robot *bot, struct eb_clip *clips, int room);

/* Put a clip on the card, in the place of one with the same name. The name says
 * when the robot shows it: "wave.ebc" and "wave-2.ebc" answer a wave, and so on
 * for the other events (eb_event_name()); any other name is for now and then. It
 * has letters, digits, spaces and _-.() only, ends in ".ebc", and has up to 55
 * characters. */
EB_API int eb_send_clip(eb_robot *bot, const char *name, const uint8_t *data, size_t size);

/* For another thread, while eb_send_clip() or eb_update() is at it: how much of
 * the file has gone, from 0 to 1. Negative when none is being sent. */
EB_API float eb_send_progress(eb_robot *bot);

EB_API int eb_remove_clip(eb_robot *bot, const char *name);

/*
 * Put a new firmware in the robot: the bytes of the file that its build makes for
 * this, zephyr.signed.bin. It returns when the robot runs the new one, in half a
 * minute or so. Another thread's frames go on until the robot restarts, and then
 * they wait. The robot needs this project's firmware, 3.2 or later, put there
 * with its bootloader.
 *
 * The robot always keeps a firmware that works: if the file is damaged, or for
 * another board, it does not use it (EB_ERR_INVALID); if the cable comes off, it goes on with
 * the firmware it has; and if the new one does not work, it goes back to the old
 * one by itself, in about 3 minutes (EB_ERR_FIRMWARE). EB_ERR_TIMEOUT: it did not
 * come back in time. A robot that has that firmware already is left as it is.
 */
EB_API int eb_update(eb_robot *bot, const uint8_t *data, size_t size);

/* The version of the firmware in such a file. Each pointer may be NULL.
 * EB_ERR_INVALID: it is not one. */
EB_API int eb_firmware_file(const uint8_t *data, size_t size, int *major, int *minor, int *patch);

/* Raw access to the 32-byte block sent with the frames: copies `len`
 * bytes (at most 32) to its start. eb_set_joints() writes bytes 0 to 24,
 * and eb_set_hold() bytes 25 and 26. */
EB_API int eb_set_extra(eb_robot *bot, const uint8_t *data, size_t len);

/* Send the image, set-points and extra block, as they are now, as the
 * next frame. Waits for the frame before it to go out, then returns at
 * once. Returns the error of the frame before if that one failed. */
EB_API int eb_sync(eb_robot *bot);

/* Wait for the frame in flight; its result. */
EB_API int eb_wait(eb_robot *bot);

/* The measured joint angles, in degrees, as of the last frame sent; zeros
 * before the first. */
EB_API int eb_get_joints(eb_robot *bot, float angles[EB_JOINT_COUNT]);

/* The robot's last 32-byte status block, raw (bytes 1 to 24: the joints). */
EB_API int eb_get_extra(eb_robot *bot, uint8_t out[EB_EXTRA_BYTES]);

/* Frames sent since eb_connect(). */
EB_API uint32_t eb_frames(const eb_robot *bot);

/* "loopback" only: the last whole frame and extra block the emulated robot
 * received (either pointer may be NULL). EB_ERR_INVALID for other robots. */
EB_API int eb_loopback_received(eb_robot *bot, uint8_t *rgb, uint8_t extra[EB_EXTRA_BYTES]);

/* "loopback" only: have the emulated robot notice something (enum eb_event),
 * as if there were a hand, or somebody lifted it. The next frame's status has
 * it. EB_ERR_INVALID for other robots and events. */
EB_API int eb_loopback_notice(eb_robot *bot, int event);

#ifdef __cplusplus
}
#endif

#endif /* ELECTRONBOT_H_ */
