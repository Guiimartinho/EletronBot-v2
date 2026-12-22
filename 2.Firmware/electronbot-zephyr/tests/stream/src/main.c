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

#include <zephyr/fs/fs.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/byteorder.h>
#include <zephyr/ztest.h>
#include <zephyr/usb/usb_ch9.h>
#include <zephyr/usb/usbh.h>

#include "card.h"
#include "display.h"
#include "joints.h"
#include "messages.h"
#include "protocol.h"
#include "robot.h"
#include "servo_bus.h"
#include "solo.h"
#include "stream.h"
#include "update.h"
#include "usb_link.h"

#ifdef CONFIG_EB_UPDATE
#include "board.h"
#endif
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
	eb_card_start();
	eb_messages_start();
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

#ifdef CONFIG_EB_UPDATE
static struct file first, second;
#endif

/* The one that runs, as far as the flash can tell. */
static void put_first_firmware(void)
{
#ifdef CONFIG_EB_UPDATE
	load(&first, "first");
	load(&second, "second");
	memset(flash(), 0xff, NEXT + NEXT_SIZE);
	memcpy(flash() + FIRST, first.data, first.size);
	eb_update_start();
#endif
}

static void *suite_setup(void)
{
	/* Each emulated servo starts at its neutral position (model angle 0). */
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		struct servo_emul_state *s = servo_emul(eb_joints[j].i2c_addr);

		zassert_not_null(s, "no emulated servo at 0x%02x", eb_joints[j].i2c_addr);
		s->angle = eb_joint_model_to_servo(&eb_joints[j], 0.0f);
	}

	zassert_ok(fs_mkfs(FS_FATFS, (uintptr_t)"SD:", NULL, 0));
	put_first_firmware();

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
 * descriptor; the class left to the interface; release 3.10. */
ZTEST(head, test_01_device_descriptor)
{
	const uint8_t *got = (const uint8_t *)&udev->dev_desc;

	zassert_equal(got[0], 18);
	zassert_equal(sys_get_le16(&got[2]), 0x0201, "bcdUSB");
	zassert_equal(got[4], 0x00, "bDeviceClass");
	zassert_equal(got[5], 0x00, "bDeviceSubClass");
	zassert_equal(got[6], 0x00, "bDeviceProtocol");
	zassert_mem_equal(&got[7], &legacy_usb_hs_device[7], 5, "packet size, VID, PID");
	zassert_equal(sys_get_le16(&got[12]), 0x0320, "bcdDevice");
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

/* ------------------------------------------------ messages, from the host SDK's code */

static uint8_t answer[512];
static size_t answer_len;

/* Ask, and check that there is an answer and what the robot says of it. */
static void ask(const struct sdk_message *m, enum eb_answer result)
{
	zassert_equal(sdk_ask(m, answer, &answer_len), 0, "message %d has no answer", m->what);
	zassert_equal(answer[EB_ANSWER_RESULT_OFF], result, "message %d: %d, not %d", m->what,
		      answer[EB_ANSWER_RESULT_OFF], result);
	zassert_between_inclusive(answer_len, EB_ANSWER_LEAST, EB_ANSWER_BYTES);
	zassert_not_equal(answer_len % 64, 0);
}

static uint32_t value(int which)
{
	return sys_get_le32(&answer[EB_ANSWER_VALUES_OFF + 4 * (which - 1)]);
}

/* A clip of one picture, with no two pixels in a row alike, so it is a large one; and the
 * picture as the display gets it. */
#define CLIP_BYTES (12 + 6 + EB_LCD_H * EB_LCD_W / 128 * (1 + 128 * 2))

static uint8_t clip[CLIP_BYTES];

static void make_clip(int shade)
{
	uint8_t *to = clip + 18;

	memcpy(clip, "EBC1", 4);
	sys_put_le16(1, &clip[4]);
	clip[6] = 1;
	clip[7] = 0;
	sys_put_le32(400, &clip[8]);
	sys_put_le16(400, &clip[12]);
	clip[14] = clip[15] = 0;
	clip[16] = EB_LCD_W;
	clip[17] = EB_LCD_H;
	for (int i = 0; i < EB_LCD_W * EB_LCD_H; i++) {
		uint16_t r = i % 32, g = (i / 240) % 64, b = shade;

		if (i % 128 == 0) {
			*to++ = 127;            /* 128 pixels as they are */
		}
		sys_put_le16(r << 11 | g << 5 | b, to);
		to += 2;
		frame[3 * i] = r << 3 | r >> 2;
		frame[3 * i + 1] = g << 2 | g >> 4;
		frame[3 * i + 2] = b << 3 | b >> 2;
	}
	zassert_equal_ptr(to, clip + sizeof(clip));
}

ZTEST(head, test_16_what_the_robot_says_of_itself)
{
	const struct sdk_message m = { .what = EB_MESSAGE_ABOUT };
	size_t len;

	ask(&m, EB_ANSWER_OK);
	zassert_mem_equal(answer, EB_ANSWER_MAGIC, 4);
	/* It is ready for the next thing at once. */
	zassert_ok(host_read(status[0], EB_STATUS_BYTES, &len, K_MSEC(50)));
	zassert_equal(len, EB_STATUS_BYTES);
	zassert_equal(value(1), 0x030200);
	zassert_equal(value(2), (IS_ENABLED(CONFIG_EB_CARD) ? EB_CAN_SHOW_CLIPS : 0) |
				(IS_ENABLED(CONFIG_EB_UPDATE) ? EB_CAN_UPDATE : 0));
	if (IS_ENABLED(CONFIG_EB_CARD)) {
		zassert_between_inclusive(value(3), 3500, 4096);
		zassert_within(value(4), value(3), 40);
	} else {
		zassert_equal(value(3), 0);
		zassert_equal(value(4), 0);
	}
#ifdef CONFIG_EB_UPDATE
	zassert_equal(value(5), build(&first));
#else
	zassert_equal(value(5), 0);
#endif
	zassert_equal(value(6), EB_UPDATE_NONE);
}

ZTEST(head, test_17_a_clip_goes_to_the_card)
{
	struct sdk_message m = { .what = EB_MESSAGE_WRITE, .name = "wave.ebc", .total = CLIP_BYTES };
	const struct sdk_message list = { .what = EB_MESSAGE_LIST };
	struct eb_stream_stats before, after;

	eb_stream_get_stats(&before);
	make_clip(7);
	for (int piece = 0; m.offset < CLIP_BYTES; piece++, m.offset += m.size) {
		m.data = clip + m.offset;
		m.size = MIN(EB_MESSAGE_DATA, CLIP_BYTES - m.offset);
		ask(&m, IS_ENABLED(CONFIG_EB_CARD) ? EB_ANSWER_OK : EB_ANSWER_UNKNOWN);
	}
	ask(&list, IS_ENABLED(CONFIG_EB_CARD) ? EB_ANSWER_OK : EB_ANSWER_UNKNOWN);
	eb_stream_get_stats(&after);
	zassert_equal(after.bad_chunks, before.bad_chunks);
	zassert_equal(after.chunks, before.chunks);
#ifdef CONFIG_EB_CARD
	zassert_equal(value(1), 1);
	zassert_equal(value(2), 1);
	zassert_equal(sys_get_le32(&answer[EB_ANSWER_HEAD]), CLIP_BYTES);
	zassert_equal(answer[EB_ANSWER_HEAD + EB_ENTRY_EVENT_OFF], EB_EVENT_WAVE);
	zassert_mem_equal(&answer[EB_ANSWER_HEAD + EB_ENTRY_LENGTH_OFF], "\x08wave.ebc", 9);

	/* The program goes, and the robot shows it. */
	k_msleep(CONFIG_EB_HOLD_MS + 1000);
	zassert_true(robot.alone);
	eb_solo_play(EB_EVENT_WAVE);
	k_msleep(300);
	zassert_mem_equal(gc9a01_emul()->ram, frame, sizeof(frame));

	/* A message does not end what it shows by itself. */
	ask(&list, EB_ANSWER_OK);
	zassert_mem_equal(gc9a01_emul()->ram, frame, sizeof(frame));
	zassert_true(robot.alone);
	k_msleep(1000);
	assert_own_face();

	m = (struct sdk_message){ .what = EB_MESSAGE_REMOVE, .name = "wave.ebc" };
	ask(&m, EB_ANSWER_OK);
	ask(&m, EB_ANSWER_NOT_FOUND);
	ask(&list, EB_ANSWER_OK);
	zassert_equal(value(1), 0);
#endif
}

ZTEST(head, test_18_messages_between_frames)
{
	static const float model[6] = { 0 };
	const struct sdk_message about = { .what = EB_MESSAGE_ABOUT };
	struct eb_stream_stats before, after;
	uint8_t extra[EB_EXTRA_BYTES];
	float measured[6];
	size_t len;

	eb_stream_get_stats(&before);
	for (int i = 0; i < 6; i++) {
		draw_face(frame, 3 * i, -i, 30 * i);
		zassert_equal(sdk_send_frame(frame, model, false, measured), 0);
		ask(&about, EB_ANSWER_OK);
		zassert_equal(sdk_send_frame(frame, model, false, measured), 0);
		k_msleep(20);
		zassert_mem_equal(gc9a01_emul()->ram, frame, sizeof(frame));
	}
	eb_stream_get_stats(&after);
	zassert_equal(after.frames - before.frames, 12);
	zassert_equal(after.bad_chunks, before.bad_chunks);
	zassert_equal(after.resyncs, before.resyncs);

	/* A program stops in the middle of a frame, and the next one asks first. */
	make_extra(extra, false, model);
	zassert_ok(host_send_chunk(frame, 0, extra, status[0]));
	zassert_ok(host_send_chunk(frame, 1, extra, status[1]));
	ask(&about, EB_ANSWER_OK);
	draw_face(frame, -9, 9, 100);
	zassert_equal(sdk_send_frame(frame, model, false, measured), 0);
	k_msleep(20);
	zassert_mem_equal(gc9a01_emul()->ram, frame, sizeof(frame));

	/* One that asks and does not wait for the answer. The next one gets its own. */
	zassert_ok(host_read(status[0], EB_STATUS_BYTES, &len, K_SECONDS(1)));
	memset(clip, 0, EB_MESSAGE_HEAD);
	memcpy(clip, EB_MESSAGE_MAGIC, 4);
	clip[EB_MESSAGE_WHAT_OFF] = EB_MESSAGE_ABOUT;
	clip[EB_MESSAGE_NUMBER_OFF + 1] = 0xff;
	zassert_ok(host_write(clip, EB_MESSAGE_HEAD, K_SECONDS(1)));
	k_msleep(100);
	ask(&about, EB_ANSWER_OK);
	draw_face(frame, 9, 0, 10);
	zassert_ok(host_write(clip, 0, K_SECONDS(1)));
	zassert_equal(sdk_send_frame(frame, model, false, measured), 0);
	k_msleep(20);
	zassert_mem_equal(gc9a01_emul()->ram, frame, sizeof(frame));
}

ZTEST(head, test_19_messages_that_make_no_sense)
{
	struct sdk_message m = { .what = 77 };
	struct eb_stream_stats before, after;
	size_t len;

	ask(&m, EB_ANSWER_UNKNOWN);
	zassert_equal(answer[EB_MESSAGE_WHAT_OFF], 77);

	/* A name with no end, which goes on in the data; and more data than there is. */
	for (int i = 0; i < 2; i++) {
		memset(clip, 0, EB_MESSAGE_HEAD + 8);
		memcpy(clip, EB_MESSAGE_MAGIC, 4);
		if (i == 0) {
			clip[EB_MESSAGE_WHAT_OFF] = EB_MESSAGE_REMOVE;
			memset(&clip[EB_MESSAGE_NAME_OFF], 'a', EB_MESSAGE_NAME);
			memcpy(&clip[EB_MESSAGE_HEAD], "b.ebc", 5);
		} else {
			clip[EB_MESSAGE_WHAT_OFF] = EB_MESSAGE_WRITE;
			memcpy(&clip[EB_MESSAGE_NAME_OFF], "up.ebc", 6);
			clip[EB_MESSAGE_TOTAL_OFF] = clip[EB_MESSAGE_SIZE_OFF] = 9;
		}
		zassert_ok(host_read(answer, sizeof(answer), &len, K_SECONDS(1)));
		zassert_equal(len, EB_STATUS_BYTES);
		zassert_ok(host_write(clip, EB_MESSAGE_HEAD + 8, K_SECONDS(1)));
		zassert_ok(host_read(answer, sizeof(answer), &len, K_SECONDS(1)));
		zassert_mem_equal(answer, EB_ANSWER_MAGIC, 4);
		zassert_equal(answer[EB_ANSWER_RESULT_OFF], EB_ANSWER_WRONG);
	}

	/* Too short to be one: dropped, as anything else that is no chunk. */
	eb_stream_get_stats(&before);
	zassert_ok(host_read(answer, sizeof(answer), &len, K_SECONDS(1)));
	zassert_ok(host_write((const uint8_t *)EB_MESSAGE_MAGIC, 4, K_SECONDS(1)));
	k_msleep(20);
	eb_stream_get_stats(&after);
	zassert_equal(after.bad_chunks, before.bad_chunks + 1);
	m.what = EB_MESSAGE_ABOUT;
	ask(&m, EB_ANSWER_OK);
}

static void find_messages(const struct k_thread *thread, void *found)
{
	const char *name = k_thread_name_get((k_tid_t)thread);

	if (name != NULL && strcmp(name, "messages") == 0) {
		*(k_tid_t *)found = (k_tid_t)thread;
	}
}

/* The thread that answers them. While it is suspended, no answer comes. */
static k_tid_t messages_thread(void)
{
	k_tid_t messages = NULL;

	k_thread_foreach(find_messages, &messages);
	zassert_not_null(messages);
	return messages;
}

/* Ask, and do not wait. */
static void ask_only(enum eb_message what)
{
	size_t len;

	memset(clip, 0, EB_MESSAGE_HEAD);
	memcpy(clip, EB_MESSAGE_MAGIC, 4);
	clip[EB_MESSAGE_WHAT_OFF] = what;
	zassert_ok(host_read(answer, sizeof(answer), &len, K_SECONDS(1)));
	zassert_equal(len, EB_STATUS_BYTES);
	zassert_ok(host_write(clip, EB_MESSAGE_HEAD, K_SECONDS(1)));
	k_msleep(5);
}

static void resume_messages(struct k_work *work)
{
	ARG_UNUSED(work);
	k_thread_resume(messages_thread());
}

static K_WORK_DELAYABLE_DEFINE(resume_later, resume_messages);

static void reset_while_it_answers(bool frames)
{
	static const float model[6] = { 0 };
	const struct sdk_message about = { .what = EB_MESSAGE_ABOUT };
	struct eb_stream_stats before, after;
	float measured[6];
	size_t len;

	eb_stream_get_stats(&before);
	for (int i = 0; i < 9; i++) {
		if (frames && i % 3 == 2) {
			/* With a program's picture on the display, not the robot's own face. */
			zassert_equal(sdk_send_frame(frame, model, false, measured), 0);
		}
		k_thread_suspend(messages_thread());
		ask_only(EB_MESSAGE_ABOUT);
		zassert_ok(host_configure(0));
		zassert_ok(host_configure(1));
		if (i % 3 == 0) {
			/* Nobody gets the answer to the one that is gone. */
			k_thread_resume(messages_thread());
			for (int j = 0; j < 2; j++) {
				zassert_ok(host_read(answer, sizeof(answer), &len, K_SECONDS(1)));
				zassert_equal(len, EB_STATUS_BYTES);
			}
		} else {
			/* The next program asks before the robot is done with that. It waits. */
			k_work_schedule(&resume_later, K_MSEC(200));
		}
		ask(&about, EB_ANSWER_OK);
	}
	eb_stream_get_stats(&after);
	zassert_equal(after.bad_chunks, before.bad_chunks);
}

ZTEST(head, test_05b_the_link_is_reset_before_any_frame)
{
	reset_while_it_answers(false);
}

ZTEST(head, test_20_the_link_is_reset_while_it_answers)
{
	reset_while_it_answers(true);
}

/* No frames come while the host waits for an answer, and a card may take its time to write:
 * the robot does not take the program for gone. */
ZTEST(head, test_21_a_slow_answer)
{
	static const float model[6] = { 5.0f };
	uint8_t extra[EB_EXTRA_BYTES];
	k_tid_t messages = messages_thread();
	size_t len;

	make_extra(extra, true, model);
	extra[EB_EXTRA_MARK_OFF] = EB_EXTRA_MARK;
	extra[EB_EXTRA_HOLD_OFF] = 3;           /* 0.3 s */

	/* Whatever the robot was at when the answer came. */
	for (int ms = 700; ms <= 1000; ms += 60) {
		settle(extra);
		zassert_false(robot.alone);
		k_thread_suspend(messages);
		ask_only(EB_MESSAGE_ABOUT);
		k_msleep(ms);
		zassert_false(robot.alone);
		zassert_true(robot.enabled);
		k_thread_resume(messages);
		zassert_ok(host_read(answer, sizeof(answer), &len, K_SECONDS(1)));
		zassert_mem_equal(answer, EB_ANSWER_MAGIC, 4);

		/* From the answer on, it is the host's turn. */
		k_msleep(280);
		zassert_false(robot.alone);
		k_msleep(100);
		zassert_true(robot.alone);
	}
}

/* ------------------------------------------------ a new firmware (more in tests/update) */

#ifdef CONFIG_EB_UPDATE

static volatile int restarts;

void eb_update_restart(void)
{
	restarts++;
}

static void send_firmware(const struct file *f, enum eb_answer at_the_end)
{
	struct sdk_message m = { .what = EB_MESSAGE_UPDATE, .total = f->size };

	for (; m.offset < m.total; m.offset += m.size) {
		m.data = f->data + m.offset;
		m.size = MIN(EB_MESSAGE_DATA, m.total - m.offset);
		ask(&m, m.offset + m.size < m.total ? EB_ANSWER_OK : at_the_end);
	}
}

ZTEST(head, test_22_a_new_firmware)
{
	static const float model[6] = { 0 };
	const struct sdk_message about = { .what = EB_MESSAGE_ABOUT };
	static struct file another;
	float measured[6];

	load(&another, "for_another");
	send_firmware(&another, EB_ANSWER_WRONG);
	ask(&about, EB_ANSWER_OK);
	zassert_equal(value(6), EB_UPDATE_NONE);

	send_firmware(&second, EB_ANSWER_OK);
	ask(&about, EB_ANSWER_OK);
	zassert_equal(value(5), build(&first));
	zassert_equal(value(6), EB_UPDATE_READY);
	/* It goes on as it was until somebody restarts it. */
	draw_face(frame, 3, 3, 30);
	zassert_equal(sdk_send_frame(frame, model, false, measured), 0);
	k_msleep(20);
	zassert_mem_equal(gc9a01_emul()->ram, frame, sizeof(frame));
	zassert_equal(restarts, 0);

	/* The new one starts, and this is the first answer that a program reads from it. */
	zassert_true(bootloader());
	eb_update_start();
	ask(&about, EB_ANSWER_OK);
	zassert_equal(value(5), build(&second));
	zassert_equal(value(6), EB_UPDATE_TRIAL);
	ask(&about, EB_ANSWER_OK);
	zassert_equal(value(6), EB_UPDATE_NONE);
	zassert_false(bootloader(), "the old one is back");
}

static float joint_at(int j)
{
	return eb_joint_servo_to_model(&eb_joints[j], servo_emul(eb_joints[j].i2c_addr)->angle);
}

/* The last test: after it there is no robot on the bus. */
ZTEST(head, test_23_a_restart)
{
	static const float up[6] = { 10.0f, 20.0f, 150.0f, 20.0f, 150.0f, 60.0f };
	const struct sdk_message about = { .what = EB_MESSAGE_ABOUT };
	uint8_t extra[EB_EXTRA_BYTES];
	size_t len;

	/* The program goes without reading the answer: the robot stays. */
	ask_only(EB_MESSAGE_RESTART);
	zassert_ok(host_configure(0));
	zassert_ok(host_configure(1));
	k_msleep(200);
	ask(&about, EB_ANSWER_OK);
	k_msleep(200);
	zassert_equal(restarts, 0);
	zassert_ok(host_read(status[0], EB_STATUS_BYTES, &len, K_SECONDS(1)));

	/* Its servos hold their joints up, for as long as the program is there, however quiet; and
	 * they would do it all the time that a restart takes. */
	make_extra(extra, true, up);
	extra[EB_EXTRA_MARK_OFF] = EB_EXTRA_MARK;
	extra[EB_EXTRA_HOLD_OFF] = 0;
	settle(extra);
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		zassert_true(servo_emul(eb_joints[j].i2c_addr)->enabled);
		zassert_within(joint_at(j), up[j], 1.0f);
	}
	ask_only(EB_MESSAGE_RESTART);
	/* A piece of another picture comes at the last moment, and changes nothing. */
	k_thread_suspend(&engine_thread);
	zassert_ok(host_read(answer, sizeof(answer), &len, K_SECONDS(1)));
	zassert_mem_equal(answer, EB_ANSWER_MAGIC, 4);
	zassert_equal(answer[EB_ANSWER_RESULT_OFF], EB_ANSWER_OK);
	memcpy(clip + EB_CHUNK_IMAGE_BYTES, extra, sizeof(extra));
	zassert_ok(host_write(clip, EB_RX_BUF_BYTES, K_SECONDS(1)));
	k_thread_resume(&engine_thread);
	k_msleep(100);
	zassert_false(host_has_device());
	zassert_equal(restarts, 0);
	for (int ms = 0; restarts == 0; ms += 10) {
		zassert_true(ms < 5000);
		k_msleep(10);
	}
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		zassert_false(servo_emul(eb_joints[j].i2c_addr)->enabled);
		zassert_within(joint_at(j), 0.0f, 1.0f);
	}
}

#else

ZTEST(head, test_22_no_new_firmware)
{
	const struct sdk_message messages[] = {
		{ .what = EB_MESSAGE_UPDATE, .total = 4, .size = 4, .data = clip },
		{ .what = EB_MESSAGE_RESTART },
		{ .what = EB_MESSAGE_ABOUT },
	};

	ask(&messages[0], EB_ANSWER_UNKNOWN);
	ask(&messages[1], EB_ANSWER_UNKNOWN);
	ask(&messages[2], EB_ANSWER_OK);
}

#endif

ZTEST_SUITE(head, NULL, suite_setup, NULL, NULL, NULL);
