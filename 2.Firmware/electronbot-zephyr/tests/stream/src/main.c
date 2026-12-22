/*
 * The head firmware on native_sim, end to end: the real application code
 * (USB class, stream engine, LCD driver, joints, servo bus) runs against an
 * emulated GC9A01 on SPI, six emulated ServoDrive boards on I2C, and a host
 * on the virtual USB bus that does what the PC SDK does.
 *
 * Expected values come from the original firmware's sources
 * (legacy_reference.h, generated at build time), from the joint table, or
 * from the USB and Microsoft OS 2.0 specifications for what this firmware
 * does differently. (tests/life has what the robot's own face looks like.)
 */
#include <math.h>
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/sys/byteorder.h>
#include <zephyr/ztest.h>
#include <zephyr/usb/usb_ch9.h>
#include <zephyr/usb/usbh.h>

#include "display.h"
#include "joints.h"
#include "protocol.h"
#include "robot.h"
#include "servo_bus.h"
#include "solo.h"
#include "stream.h"
#include "usb_link.h"

#include "gc9a01_emul.h"
#include "host.h"
#include "legacy_reference.h"
#include "sdk_link.h"
#include "servo_emul.h"

static struct eb_robot robot;
static struct usb_device *udev;
static uint8_t frame[EB_FRAME_BYTES];
static uint8_t status[EB_CHUNKS][EB_STATUS_BYTES];

K_THREAD_STACK_DEFINE(engine_stack, 4096);
static struct k_thread engine_thread;
static K_SEM_DEFINE(engine_ready, 0, 1);

static void engine_main(void *a, void *b, void *c)
{
	ARG_UNUSED(a);
	ARG_UNUSED(b);
	ARG_UNUSED(c);

	/* main.c, after eb_link_init() */
	zassert_ok(eb_display_init());
	zassert_ok(eb_display_set_window(0, EB_LCD_W - 1, 0, EB_LCD_H - 1));
	zassert_ok(eb_servo_bus_init());
	eb_robot_init(&robot);
	k_sem_give(&engine_ready);
	eb_stream_run(&robot);
}

/* A face for the round screen: two eyes looking towards (dx, dy). Pixels
 * are stored R, G, B, as the SDK sends them (it converts OpenCV's BGR). */
static void draw_face(uint8_t *img, int dx, int dy, uint8_t tint)
{
	for (int y = 0; y < EB_LCD_H; y++) {
		for (int x = 0; x < EB_LCD_W; x++) {
			uint8_t *px = &img[(y * EB_LCD_W + x) * 3];
			int r = 20, g = 24, b = 40 + tint;

			for (int e = 0; e < 2; e++) {
				int ex = e == 0 ? 78 : 162, ey = 112;
				int d2 = (x - ex) * (x - ex) + (y - ey) * (y - ey);
				int p2 = (x - ex - dx) * (x - ex - dx) + (y - ey - dy) * (y - ey - dy);

				if (d2 < 38 * 38) {
					r = g = b = 236;
				}
				if (p2 < 16 * 16) {
					r = 30, g = 120 + tint, b = 200;
				}
				if (p2 < 7 * 7) {
					r = g = b = 8;
				}
			}
			px[0] = r;
			px[1] = g;
			px[2] = b;
		}
	}
}

static void make_extra(uint8_t extra[EB_EXTRA_BYTES], bool enable, const float model[6])
{
	struct eb_extra_data d = { .enable = enable };

	memcpy(d.joints, model, sizeof(d.joints));
	eb_extra_encode(&d, extra);
}

/* Frames until the joints are where `extra` sends them: with CONFIG_EB_SAFETY they take
 * their time. The virtual bus takes none, so the host waits between frames as a real one. */
static void settle(const uint8_t extra[EB_EXTRA_BYTES])
{
	for (int i = 0; i < (IS_ENABLED(CONFIG_EB_SAFETY) ? 40 : 1); i++) {
		zassert_ok(host_sync(frame, extra, status));
		k_msleep(33);
	}
}

static void *suite_setup(void)
{
	/* Each emulated servo starts at its neutral position (model angle 0). */
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		struct servo_emul_state *s = servo_emul(eb_joints[j].i2c_addr);

		zassert_not_null(s, "no emulated servo at 0x%02x", eb_joints[j].i2c_addr);
		s->angle = eb_joint_model_to_servo(&eb_joints[j], 0.0f);
	}

	/* The real panel starts with anything in its memory. */
	memset(gc9a01_emul()->ram, 0xaa, sizeof(gc9a01_emul()->ram));
	zassert_ok(host_init());
	zassert_ok(eb_link_init());

	k_thread_create(&engine_thread, engine_stack, K_THREAD_STACK_SIZEOF(engine_stack),
			engine_main, NULL, NULL, NULL, K_PRIO_PREEMPT(5), 0, K_NO_WAIT);
	zassert_ok(k_sem_take(&engine_ready, K_SECONDS(5)));

	udev = host_wait_device(K_SECONDS(5));
	zassert_not_null(udev, "device not configured by the host");
	return NULL;
}

/* The original's packet size, IDs and strings; USB 2.01, for the BOS
 * descriptor; the class left to the interface; release 3.00. */
ZTEST(head, test_01_device_descriptor)
{
	const uint8_t *got = (const uint8_t *)&udev->dev_desc;

	zassert_equal(got[0], 18);
	zassert_equal(sys_get_le16(&got[2]), 0x0201, "bcdUSB");
	zassert_equal(got[4], 0x00, "bDeviceClass");
	zassert_equal(got[5], 0x00, "bDeviceSubClass");
	zassert_equal(got[6], 0x00, "bDeviceProtocol");
	zassert_mem_equal(&got[7], &legacy_usb_hs_device[7], 5, "packet size, VID, PID");
	zassert_equal(sys_get_le16(&got[12]), 0x0300, "bcdDevice");
	zassert_mem_equal(&got[14], &legacy_usb_hs_device[14], 4, "strings, configurations");
}

/* One vendor-specific interface with the original's bulk endpoints, 512
 * bytes at high speed, and the original's configuration attributes. */
ZTEST(head, test_02_configuration_descriptor)
{
	static const uint8_t interface[] = {
		9, USB_DESC_INTERFACE, 0, 0, 2, 0xFF, 0x00, 0x00, 0,
		7, USB_DESC_ENDPOINT, EB_EP_OUT, USB_EP_TYPE_BULK, 0x00, 0x02, 0,
		7, USB_DESC_ENDPOINT, EB_EP_IN, USB_EP_TYPE_BULK, 0x00, 0x02, 0,
	};
	uint8_t buf[255];
	size_t len;

	zassert_ok(host_get_descriptor(USB_DESC_CONFIGURATION, 0, 0, buf, sizeof(buf), &len));
	zassert_equal(len, 9 + sizeof(interface), "%u bytes", (unsigned int)len);
	zassert_equal(sys_get_le16(&buf[2]), len, "wTotalLength");
	zassert_equal(buf[4], 1, "bNumInterfaces");
	zassert_mem_equal(&buf[5], &legacy_usb_hs_config[5], 4,
			  "configuration value and string, attributes, power");
	zassert_mem_equal(&buf[9], interface, sizeof(interface));
}

static void check_string(uint8_t index, const char *expected)
{
	uint8_t buf[64];
	size_t len;

	zassert_ok(host_get_descriptor(USB_DESC_STRING, index, 0x0409, buf, sizeof(buf), &len));
	zassert_equal(buf[0], 2 + 2 * strlen(expected));
	for (size_t i = 0; i < strlen(expected); i++) {
		zassert_equal(buf[2 + 2 * i], expected[i], "string %u char %u", index, i);
		zassert_equal(buf[3 + 2 * i], 0);
	}
}

ZTEST(head, test_03_strings_are_original)
{
	uint8_t buf[64];
	size_t len;

	check_string(udev->dev_desc.iManufacturer, LEGACY_USB_MANUFACTURER);
	check_string(udev->dev_desc.iProduct, LEGACY_USB_PRODUCT);

	/* Serial number: 12 upper-case hex digits, as ST's Get_SerialNum(). */
	zassert_ok(host_get_descriptor(USB_DESC_STRING, udev->dev_desc.iSerialNumber, 0x0409,
				       buf, sizeof(buf), &len));
	zassert_equal(buf[0], 26);
	for (int i = 0; i < 12; i++) {
		char c = buf[2 + 2 * i];

		zassert_true((c >= '0' && c <= '9') || (c >= 'A' && c <= 'F'));
	}
}

static void check_utf16(const uint8_t *got, const char *expected)
{
	for (size_t i = 0; i <= strlen(expected); i++) {
		zassert_equal(got[2 * i], (uint8_t)expected[i], "character %u", (unsigned int)i);
		zassert_equal(got[2 * i + 1], 0);
	}
}

/* The BOS descriptor: a USB 2.0 extension (no link power management) and
 * the Microsoft OS 2.0 platform capability, which says how Windows 8.1 and
 * later ask for the descriptor set. */
ZTEST(head, test_04_bos_announces_microsoft_os_20_descriptors)
{
	/* D8DD60DF-4589-4CC7-9CD2-659D9E648A9F, in the specification's byte order */
	static const uint8_t msos20[16] = {
		0xDF, 0x60, 0xDD, 0xD8, 0x89, 0x45, 0xC7, 0x4C,
		0x9C, 0xD2, 0x65, 0x9D, 0x9E, 0x64, 0x8A, 0x9F,
	};
	uint8_t buf[64];
	const uint8_t *ext = &buf[5];
	const uint8_t *platform = &buf[12];
	size_t len;

	zassert_ok(host_get_descriptor(0x0F /* BOS */, 0, 0, buf, sizeof(buf), &len));
	zassert_equal(len, 5 + 7 + 28, "%u bytes", (unsigned int)len);
	zassert_equal(sys_get_le16(&buf[2]), len, "wTotalLength");
	zassert_equal(buf[4], 2, "bNumDeviceCaps");

	zassert_equal(ext[0], 7);
	zassert_equal(ext[1], 0x10, "device capability");
	zassert_equal(ext[2], 0x02, "USB 2.0 extension");
	zassert_equal(sys_get_le32(&ext[3]), 0, "no link power management");

	zassert_equal(platform[0], 28);
	zassert_equal(platform[1], 0x10, "device capability");
	zassert_equal(platform[2], 0x05, "platform");
	zassert_mem_equal(&platform[4], msos20, sizeof(msos20));
	zassert_equal(sys_get_le32(&platform[20]), 0x06030000, "Windows 8.1 and later");
	zassert_equal(sys_get_le16(&platform[24]), 162, "descriptor set length");
	zassert_not_equal(platform[26], 0, "vendor code");
	zassert_equal(platform[27], 0, "no alternate enumeration");
}

/* The descriptor set, as Windows reads it: WinUSB for the device, and the
 * device interface GUID that programs (libusb among them) open it by. */
ZTEST(head, test_05_microsoft_os_20_descriptor_set_asks_for_winusb)
{
	uint8_t bos[64];
	uint8_t set[256];
	uint8_t code;
	size_t len;

	zassert_ok(host_get_descriptor(0x0F, 0, 0, bos, sizeof(bos), &len));
	code = bos[12 + 26];

	/* wIndex 7: MS_OS_20_DESCRIPTOR_INDEX */
	zassert_ok(host_vendor_in(code, 0, 7, set, sizeof(set), &len));
	zassert_equal(len, 162, "%u bytes", (unsigned int)len);

	/* Set header */
	zassert_equal(sys_get_le16(&set[0]), 10);
	zassert_equal(sys_get_le16(&set[2]), 0x00, "set header");
	zassert_equal(sys_get_le32(&set[4]), 0x06030000, "Windows 8.1 and later");
	zassert_equal(sys_get_le16(&set[8]), 162);

	/* Compatible ID WINUSB, no sub-compatible ID */
	zassert_equal(sys_get_le16(&set[10]), 20);
	zassert_equal(sys_get_le16(&set[12]), 0x03, "compatible ID");
	zassert_mem_equal(&set[14], "WINUSB\0\0\0\0\0\0\0\0\0\0", 16);

	/* Registry property DeviceInterfaceGUIDs: a REG_MULTI_SZ with one GUID */
	zassert_equal(sys_get_le16(&set[30]), 132);
	zassert_equal(sys_get_le16(&set[32]), 0x04, "registry property");
	zassert_equal(sys_get_le16(&set[34]), 7, "REG_MULTI_SZ");
	zassert_equal(sys_get_le16(&set[36]), 42);
	check_utf16(&set[38], "DeviceInterfaceGUIDs");
	zassert_equal(sys_get_le16(&set[80]), 80);
	check_utf16(&set[82], "{DF142955-4F48-4B70-8F65-8BAA37DDA6D3}");
	zassert_equal(set[160], 0, "end of the list");
	zassert_equal(set[161], 0, "end of the list");

	/* A shorter read gives the start of the set. */
	zassert_ok(host_vendor_in(code, 0, 7, set, 10, &len));
	zassert_equal(len, 10);

	/* Another index or code is stalled. */
	zassert_not_ok(host_vendor_in(code, 0, 6, set, sizeof(set), &len));
	zassert_not_ok(host_vendor_in(code + 1, 0, 7, set, sizeof(set), &len));
}

ZTEST(head, test_06_lcd_init_sequence_is_original)
{
	struct gc9a01_emul_state *lcd = gc9a01_emul();
	const size_t n = ARRAY_SIZE(legacy_lcd_init);

	zassert_true(lcd->log_len >= n + 2, "%u commands", (unsigned int)lcd->log_len);
	for (size_t i = 0; i < n; i++) {
		const struct gc9a01_cmd_record *got = &lcd->log[i];

		zassert_equal(got->cmd, legacy_lcd_init[i].cmd, "command %u", i);
		zassert_equal(got->len, legacy_lcd_init[i].len, "command 0x%02x", got->cmd);
		zassert_mem_equal(got->data, legacy_lcd_init[i].data, got->len);
		if (legacy_lcd_init[i].delay_ms != 0 && i + 1 < lcd->log_len) {
			zassert_true(lcd->log[i + 1].time_ms - got->time_ms >=
				     legacy_lcd_init[i].delay_ms,
				     "pause after 0x%02x", got->cmd);
		}
	}

	/* Then the window, SetWindow(0, 239, 0, 239). */
	zassert_equal(lcd->log[n].cmd, 0x2A);
	zassert_mem_equal(lcd->log[n].data, ((uint8_t[]){ 0, 0, 0, 239 }), 4);
	zassert_equal(lcd->log[n + 1].cmd, 0x2B);
	zassert_mem_equal(lcd->log[n + 1].data, ((uint8_t[]){ 0, 0, 0, 239 }), 4);

	zassert_equal(lcd->madctl, 0x18);
	zassert_equal(lcd->colmod, 0x06);
	zassert_equal(lcd->deselected_writes, 0, "chip select must stay low");
	zassert_equal(lcd->writes_in_reset, 0);
	zassert_true(gc9a01_emul_backlight_on());
}

ZTEST(head, test_07_joints_start_at_zero)
{
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		zassert_true(robot.online[j], "joint %d", j + 1);
		zassert_within(robot.angle[j], 0.0f, 0.01f, "joint %d", j + 1);
	}
}

/* With no program, the robot's own face; none was running until test_08. */

#ifdef CONFIG_EB_LIFE

/* The display holds exactly the face as it was last drawn. */
static void assert_own_face(void)
{
	struct eb_solo_view v;

	eb_solo_get(&v);
	eb_face_draw(v.face, 0, EB_LCD_H, frame);
	zassert_mem_equal(gc9a01_emul()->ram, frame, sizeof(frame));
}

ZTEST(head, test_07b_its_own_face_before_any_program)
{
	struct gc9a01_emul_state *lcd = gc9a01_emul();
	struct eb_solo_view before, after;
	uint32_t bytes = lcd->pixel_bytes, pictures;
	int64_t start = k_uptime_get();

	eb_solo_get(&before);
	for (int i = 0; i < 50; i++) {
		k_msleep(100);
		assert_own_face();
	}
	eb_solo_get(&after);
	pictures = after.pictures - before.pictures;
	zassert_within(pictures * 1000 / (k_uptime_get() - start), 30, 1, "pictures in a second");
	zassert_true(lcd->pixel_bytes - bytes < pictures * EB_FRAME_BYTES * 2 / 3,
		     "only the rows that change");

	/* What the shell asks for: an expression, or a colour. */
	eb_solo_show(EB_LOOK_LOVE);
	k_msleep(1000);
	eb_solo_get(&after);
	zassert_equal(after.face->look, EB_LOOK_LOVE);
	assert_own_face();
	eb_solo_fill(0x123456);
	k_msleep(100);
	for (int i = 0; i < EB_FRAME_BYTES; i += 3) {
		zassert_mem_equal(&lcd->ram[i], ((uint8_t[]){ 0x12, 0x34, 0x56 }), 3);
	}
	k_msleep(10000);
	assert_own_face();
}

#endif

ZTEST(head, test_08_frames_reach_the_lcd_and_joints_follow)
{
	static const float model[6] = { 10.0f, 15.0f, 90.0f, 20.0f, 45.0f, -30.0f };
	struct gc9a01_emul_state *lcd = gc9a01_emul();
	uint8_t extra[EB_EXTRA_BYTES];
	uint32_t ramwr, ramwrc;
	struct eb_stream_stats st;

	make_extra(extra, true, model);
	settle(extra);
	ramwr = lcd->ramwr;
	ramwrc = lcd->ramwrc;
	for (int f = 0; f < 3; f++) {
		draw_face(frame, -12 + 12 * f, 0, 10 * f);
		zassert_ok(host_sync(frame, extra, status));
	}

	/* The status read before the next chunk carries the new angles. */
	zassert_ok(host_send_chunk(frame, 0, extra, status[0]));
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		struct servo_emul_state *s = servo_emul(eb_joints[j].i2c_addr);
		float reported = eb_get_le_float(&status[0][1 + 4 * j]);

		zassert_true(s->enabled, "joint %d motor", j + 1);
		zassert_within(s->setpoint, eb_joint_model_to_servo(&eb_joints[j], model[j]),
			       0.001f, "joint %d set-point", j + 1);
		zassert_within(reported, model[j], 0.01f, "joint %d telemetry", j + 1);
	}
	zassert_equal(status[0][0], 0);

	/* Finish that frame, then the LCD must hold exactly the last image. */
	for (int p = 1; p < EB_CHUNKS; p++) {
		zassert_ok(host_send_chunk(frame, p, extra, status[p]));
	}
	k_msleep(50);
	zassert_mem_equal(lcd->ram, frame, sizeof(frame));
	zassert_equal(lcd->ramwr - ramwr, 4, "one RAMWR per frame");
	zassert_equal(lcd->ramwrc - ramwrc, 12, "three 0x3C per frame");

	eb_stream_get_stats(&st);
	zassert_equal(st.bad_chunks, 0);
	zassert_equal(st.lcd_timeouts, 0);
}

ZTEST(head, test_09_set_point_out_of_range_is_skipped)
{
	/* Head: model -15..15 maps to servo 95..70; 40 is out of range. */
	static const float model[6] = { 40.0f, 15.0f, 90.0f, 20.0f, 45.0f, -30.0f };
	struct servo_emul_state *head = servo_emul(eb_joints[0].i2c_addr);
	uint8_t extra[EB_EXTRA_BYTES];
	float before = robot.angle[0];

	servo_emul_reset_counters();
	make_extra(extra, true, model);
	zassert_ok(host_sync(frame, extra, status));
	zassert_ok(host_send_chunk(frame, 0, extra, status[0]));

	if (IS_ENABLED(CONFIG_EB_SAFETY)) {
		zassert_within(eb_joint_servo_to_model(&eb_joints[0], head->setpoint), before, 0.01f,
			       "the servo stays with its last good set-point");
	} else {
		zassert_equal(head->set_angle_cmds, 0, "no command for an out-of-range set-point");
	}
	zassert_within(eb_get_le_float(&status[0][1]), before, 0.01f,
		       "telemetry keeps the last angle");
	zassert_equal(servo_emul(eb_joints[1].i2c_addr)->set_angle_cmds, 1);
	for (int p = 1; p < EB_CHUNKS; p++) {
		zassert_ok(host_send_chunk(frame, p, extra, status[p]));
	}
}

ZTEST(head, test_10_enable_flag_switches_motors)
{
	static const float model[6] = { 0 };
	uint8_t extra[EB_EXTRA_BYTES];

	servo_emul_reset_counters();
	make_extra(extra, false, model);
	zassert_ok(host_sync(frame, extra, status));
	zassert_ok(host_sync(frame, extra, status));
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		struct servo_emul_state *s = servo_emul(eb_joints[j].i2c_addr);

		zassert_false(s->enabled, "joint %d", j + 1);
		zassert_equal(s->enable_cmds, 1, "only when the flag changes");
	}
	zassert_false(robot.enabled);
}

ZTEST(head, test_11_malformed_transfer_is_dropped)
{
	static const float model[6] = { 0 };
	uint8_t extra[EB_EXTRA_BYTES];
	uint8_t junk[100] = { 0 };
	struct eb_stream_stats before, after;
	size_t len;

	eb_stream_get_stats(&before);
	zassert_ok(host_read(status[0], EB_STATUS_BYTES, &len, K_SECONDS(1)));
	zassert_ok(host_write(junk, sizeof(junk), K_SECONDS(1)));
	k_msleep(20);
	eb_stream_get_stats(&after);
	zassert_equal(after.bad_chunks, before.bad_chunks + 1);

	/* The host starts over with a full frame (it waits for a status
	 * first; the device offers one after its quiet timeout). */
	draw_face(frame, 0, 10, 0);
	make_extra(extra, false, model);
	zassert_ok(host_sync(frame, extra, status));
	k_msleep(50);
	zassert_mem_equal(gc9a01_emul()->ram, frame, sizeof(frame));
}

ZTEST(head, test_12_host_restart_mid_frame_resyncs)
{
	static const float model[6] = { 0 };
	uint8_t extra[EB_EXTRA_BYTES];
	struct eb_stream_stats before, after;

	eb_stream_get_stats(&before);
	make_extra(extra, false, model);
	draw_face(frame, 10, -10, 40);
	zassert_ok(host_send_chunk(frame, 0, extra, status[0]));
	zassert_ok(host_send_chunk(frame, 1, extra, status[1]));

	/* The program stops after 2 chunks; a new one starts a while later. */
	k_msleep(CONFIG_EB_RESYNC_TIMEOUT_MS * 3);
	draw_face(frame, -10, 10, 80);
	zassert_ok(host_sync(frame, extra, status));
	k_msleep(50);

	eb_stream_get_stats(&after);
	zassert_equal(after.resyncs, before.resyncs + 1);
	zassert_mem_equal(gc9a01_emul()->ram, frame, sizeof(frame),
			  "rows in place after the restart");
}

ZTEST(head, test_13_missing_servo_does_not_stop_the_stream)
{
	static const float model[6] = { 5.0f, 5.0f, 5.0f, 5.0f, 5.0f, 5.0f };
	struct servo_emul_state *s = servo_emul(eb_joints[2].i2c_addr);
	uint8_t extra[EB_EXTRA_BYTES];

	s->offline = true;
	make_extra(extra, false, model);
	zassert_ok(host_sync(frame, extra, status));
	zassert_ok(host_sync(frame, extra, status));
	zassert_false(robot.online[2]);
	zassert_true(robot.online[1]);

	s->offline = false;
	zassert_ok(host_sync(frame, extra, status));
	zassert_true(robot.online[2]);
}

/* The host SDK's own protocol code (3.Software/electronbot-sdk) as the PC:
 * its frames reach the LCD and its set-points the servos, with nothing for
 * the firmware to drop, and it reads the joints back a frame later. */
ZTEST(head, test_14_the_host_sdk_drives_the_robot)
{
	static const float model[6] = { -10.0f, 25.0f, 120.0f, 5.0f, -15.0f, 60.0f };
	struct eb_stream_stats before, after;
	float measured[6];

	eb_stream_get_stats(&before);
	draw_face(frame, 0, 12, 60);
	for (int i = 0; IS_ENABLED(CONFIG_EB_SAFETY) && i < 40; i++) {
		zassert_equal(sdk_send_frame(frame, model, true, measured), 0);
		k_msleep(33);
	}
	zassert_equal(sdk_send_frame(frame, model, true, measured), 0);
	zassert_equal(sdk_send_frame(frame, model, true, measured), 0);
	k_msleep(50);

	zassert_mem_equal(gc9a01_emul()->ram, frame, sizeof(frame));
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		struct servo_emul_state *s = servo_emul(eb_joints[j].i2c_addr);

		zassert_true(s->enabled, "joint %d motor", j + 1);
		zassert_within(s->setpoint, eb_joint_model_to_servo(&eb_joints[j], model[j]),
			       0.001f, "joint %d set-point", j + 1);
		zassert_within(measured[j], model[j], 0.01f, "joint %d telemetry", j + 1);
	}
	eb_stream_get_stats(&after);
	zassert_equal(after.bad_chunks, before.bad_chunks);
	zassert_equal(after.resyncs, before.resyncs);
}

/* A frame with this one's hold time, in tenths of a second, and the motors off. */
static void send_and_hold(uint8_t tenths)
{
	static const float model[6] = { 0 };
	uint8_t extra[EB_EXTRA_BYTES];

	make_extra(extra, false, model);
	extra[EB_EXTRA_MARK_OFF] = EB_EXTRA_MARK;
	extra[EB_EXTRA_HOLD_OFF] = tenths;
	zassert_ok(host_sync(frame, extra, status));
}

ZTEST(head, test_14b_the_last_picture_stays_for_a_while)
{
	draw_face(frame, 3, 5, 20);
	send_and_hold(3);
	k_msleep(280);
	zassert_mem_equal(gc9a01_emul()->ram, frame, sizeof(frame));
	k_msleep(1000);
	zassert_true(robot.alone);
#ifdef CONFIG_EB_LIFE
	assert_own_face();
#else
	zassert_mem_equal(gc9a01_emul()->ram, frame, sizeof(frame), "or for ever, as in the original");
#endif
}

#ifdef CONFIG_EB_LIFE

ZTEST(head, test_14c_programs_come_and_go)
{
	struct gc9a01_emul_state *lcd = gc9a01_emul();
	struct eb_stream_stats before, after;

	eb_stream_get_stats(&before);
	zassert_true(robot.alone);

	/* The next program may come at any moment, also with a face half drawn. */
	lcd->real_time = true;
	for (int i = 0; i < 40; i++) {
		k_msleep(150 + i * 3 % 35);
		zassert_true(robot.alone);
		draw_face(frame, i - 20, 20 - i, 6 * i);
		send_and_hold(1);
		zassert_false(robot.alone);
		k_msleep(40);
		zassert_mem_equal(lcd->ram, frame, sizeof(frame), "program %d", i);
	}

	/* Asked to, it waits for ever. */
	send_and_hold(0);
	k_msleep(CONFIG_EB_HOLD_MS + 5000);
	zassert_mem_equal(lcd->ram, frame, sizeof(frame));

	/* But not for a program that let go of the robot. */
	zassert_ok(host_configure(0));
	k_msleep(1000);
	zassert_true(robot.alone);
	lcd->real_time = false;         /* so that no picture is half way */
	k_msleep(100);
	assert_own_face();
	zassert_ok(host_configure(1));
	k_msleep(100);
	zassert_true(robot.alone, "nothing came yet");
	draw_face(frame, -7, 0, 70);
	send_and_hold(3);
	k_msleep(40);
	zassert_mem_equal(lcd->ram, frame, sizeof(frame));

	eb_stream_get_stats(&after);
	zassert_equal(after.lcd_timeouts, before.lcd_timeouts);
	zassert_equal(after.resyncs, before.resyncs);
	zassert_equal(after.bad_chunks, before.bad_chunks);
}

#endif

ZTEST(head, test_15_save_the_lcd_image)
{
	static const float model[6] = { 0 };
	uint8_t extra[EB_EXTRA_BYTES];

	draw_face(frame, 8, -6, 0);
	make_extra(extra, false, model);
	zassert_ok(host_sync(frame, extra, status));
	k_msleep(50);
	zassert_ok(gc9a01_emul_save_ppm(EB_LCD_PPM_PATH));
}

ZTEST_SUITE(head, NULL, suite_setup, NULL, NULL, NULL);
