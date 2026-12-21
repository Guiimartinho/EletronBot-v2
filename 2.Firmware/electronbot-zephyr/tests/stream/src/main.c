/*
 * The head firmware on native_sim, end to end: the real application code
 * (USB class, stream engine, LCD driver, joints, servo bus) runs against an
 * emulated GC9A01 on SPI, six emulated ServoDrive boards on I2C, and a host
 * on the virtual USB bus that does what the PC SDK does.
 *
 * Expected values come from the original firmware's sources
 * (legacy_reference.h, generated at build time) or from the joint table.
 */
#include <math.h>
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/ztest.h>
#include <zephyr/usb/usb_ch9.h>
#include <zephyr/usb/usbh.h>

#include "display.h"
#include "joints.h"
#include "protocol.h"
#include "robot.h"
#include "servo_bus.h"
#include "stream.h"
#include "usb_link.h"

#include "gc9a01_emul.h"
#include "host.h"
#include "legacy_reference.h"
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

static void *suite_setup(void)
{
	/* Each emulated servo starts at its neutral position (model angle 0). */
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		struct servo_emul_state *s = servo_emul(eb_joints[j].i2c_addr);

		zassert_not_null(s, "no emulated servo at 0x%02x", eb_joints[j].i2c_addr);
		s->angle = eb_joint_model_to_servo(&eb_joints[j], 0.0f);
	}

	zassert_ok(host_init());
	zassert_ok(eb_link_init());

	k_thread_create(&engine_thread, engine_stack, K_THREAD_STACK_SIZEOF(engine_stack),
			engine_main, NULL, NULL, NULL, K_PRIO_PREEMPT(5), 0, K_NO_WAIT);
	zassert_ok(k_sem_take(&engine_ready, K_SECONDS(5)));

	udev = host_wait_device(K_SECONDS(5));
	zassert_not_null(udev, "device not configured by the host");
	return NULL;
}

ZTEST(head, test_01_device_descriptor_is_original)
{
	zassert_mem_equal(&udev->dev_desc, legacy_usb_hs_device, sizeof(legacy_usb_hs_device));
}

ZTEST(head, test_02_configuration_descriptor_is_original)
{
	uint8_t buf[255];
	size_t len;

	zassert_ok(host_get_descriptor(USB_DESC_CONFIGURATION, 0, 0, buf, sizeof(buf), &len));
	zassert_equal(len, sizeof(legacy_usb_hs_config), "%u bytes", (unsigned int)len);
	zassert_mem_equal(buf, legacy_usb_hs_config, sizeof(legacy_usb_hs_config));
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

ZTEST(head, test_04_lcd_init_sequence_is_original)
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

ZTEST(head, test_05_joints_start_at_zero)
{
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		zassert_true(robot.online[j], "joint %d", j + 1);
		zassert_within(robot.angle[j], 0.0f, 0.01f, "joint %d", j + 1);
	}
}

ZTEST(head, test_06_frames_reach_the_lcd_and_joints_follow)
{
	static const float model[6] = { 10.0f, 15.0f, 90.0f, 20.0f, 45.0f, -30.0f };
	struct gc9a01_emul_state *lcd = gc9a01_emul();
	uint8_t extra[EB_EXTRA_BYTES];
	uint32_t ramwr = lcd->ramwr, ramwrc = lcd->ramwrc;
	struct eb_stream_stats st;

	make_extra(extra, true, model);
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

ZTEST(head, test_07_set_point_out_of_range_is_skipped)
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

	zassert_equal(head->set_angle_cmds, 0, "no command for an out-of-range set-point");
	zassert_within(eb_get_le_float(&status[0][1]), before, 0.01f,
		       "telemetry keeps the last angle");
	zassert_equal(servo_emul(eb_joints[1].i2c_addr)->set_angle_cmds, 1);
	for (int p = 1; p < EB_CHUNKS; p++) {
		zassert_ok(host_send_chunk(frame, p, extra, status[p]));
	}
}

ZTEST(head, test_08_enable_flag_switches_motors)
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

ZTEST(head, test_09_malformed_transfer_is_dropped)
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

ZTEST(head, test_10_host_restart_mid_frame_resyncs)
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

ZTEST(head, test_11_missing_servo_does_not_stop_the_stream)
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

ZTEST(head, test_12_save_the_lcd_image)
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
