/*
 * Bring-up shell on the debug UART (USART1, 115200).
 *
 *   eb status                          stream counters and the joints
 *   eb senses                          what the gesture and motion sensors say
 *   eb servo get <joint>               angle the servo reports
 *   eb servo set <joint> <degrees>     servo set-point, in the servo's units
 *   eb servo enable <joint> <0|1>      motor on/off
 *   eb servo config <joint> <item> <value>
 *        item: id (new joint number 1-6), kp, ki, kv, kd, torque, init
 *   eb lcd fill <rrggbb>               fill the LCD (with no host streaming)
 *   eb face [name]                     the robot's own face, or one of its expressions
 *   eb card [event]                    the microSD card, or a clip of it: what the robot
 *                                      answers to an event, or "other"
 *   eb update [take|keep]              this firmware, and whether there is a new one; use the
 *                                      one in the second place; end the trial of this one
 *   eb restart
 *   eb watchdog                        stop feeding the watchdog: the chip
 *                                      restarts after CONFIG_EB_WATCHDOG_MS
 *
 * Joints are numbered 1-6 as in the host SDK: 1 head, 2 left arm roll,
 * 3 left arm pitch, 4 right arm roll, 5 right arm pitch, 6 body. A new
 * ServoDrive answers as joint 6 (address 12), so IDs are given one servo at
 * a time.
 */
#include <stdlib.h>
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/shell/shell.h>

#include "card.h"
#include "display.h"
#include "joints.h"
#include "protocol.h"
#include "sensors.h"
#include "servo_bus.h"
#include "solo.h"
#include "stream.h"
#include "update.h"
#include "watchdog.h"

static int parse_joint(const struct shell *sh, const char *arg)
{
	long j = strtol(arg, NULL, 10);

	if (j < 1 || j > EB_JOINT_COUNT) {
		shell_error(sh, "joint must be 1-%d", EB_JOINT_COUNT);
		return -1;
	}
	return (int)j - 1;
}

static int cmd_status(const struct shell *sh, size_t argc, char **argv)
{
	const struct eb_robot *r = eb_stream_robot();
	struct eb_stream_stats st;
	uint8_t status[EB_STATUS_BYTES];

	ARG_UNUSED(argc);
	ARG_UNUSED(argv);
	eb_stream_get_stats(&st);
	shell_print(sh, "chunks %u frames %u resyncs %u dropped %u lcd timeouts %u",
		    st.chunks, st.frames, st.resyncs, st.bad_chunks, st.lcd_timeouts);
	if (r == NULL) {
		return 0;
	}
	eb_robot_status(r, status);
	shell_print(sh, "motors %s%s, servo bus errors %u", r->enabled ? "on" : "off",
		    (status[EB_STATUS_FLAGS_OFF] & EB_STATUS_PARKED) != 0 ? " (no host)" : "",
		    r->bus_errors);
	for (int j = 0; j < EB_JOINT_COUNT; j++) {
		const char *how = "";

		if ((status[EB_STATUS_MISSING_OFF] & BIT(j)) != 0) {
			how = ", no answer from its servo";
		} else if ((status[EB_STATUS_FLAGS_OFF] & BIT(j)) != 0) {
			how = ", blocked";
		}
		shell_print(sh, "joint %d (%s): %.1f, set to %.1f%s", j + 1, eb_joints[j].name,
			    (double)r->angle[j], (double)r->setpoint[j], how);
	}
	return 0;
}

#ifdef CONFIG_EB_SENSES

static int cmd_senses(const struct shell *sh, size_t argc, char **argv)
{
	struct eb_sensors_view v;
	const struct eb_senses *s = &v.senses;

	ARG_UNUSED(argc);
	ARG_UNUSED(argv);
	eb_sensors_get(&v);
	shell_print(sh, "gesture sensor: %s, motion sensor: %s", v.gestures ? "ok" : "no answer",
		    v.motion ? "ok" : "no answer");
	shell_print(sh, "last event: %s (number %u)%s", eb_senses_name(s->event), s->count,
		    s->held ? ", in somebody's hands" : "");
	if (v.motion) {
		shell_print(sh, "acceleration %.2f forwards, %.2f left, %.2f up (g)",
			    (double)v.accel[0], (double)v.accel[1], (double)v.accel[2]);
		shell_print(sh, "rates %.1f, %.1f, %.1f; restless %.2f, leaning %.1f (degrees/s), "
			    "jolt %.3f g", (double)v.rate[0], (double)v.rate[1], (double)v.rate[2],
			    (double)s->restless, (double)s->swing, (double)s->jolt);
	}
	return 0;
}
#endif

static int cmd_watchdog(const struct shell *sh, size_t argc, char **argv)
{
	ARG_UNUSED(argc);
	ARG_UNUSED(argv);
	if (!eb_watchdog_starve()) {
		shell_error(sh, "no watchdog is running");
		return -ENODEV;
	}
	shell_print(sh, "the chip restarts in %d ms or less", CONFIG_EB_WATCHDOG_MS);
	return 0;
}

#ifdef CONFIG_EB_UPDATE

static int cmd_update(const struct shell *sh, size_t argc, char **argv)
{
	static const char *const states[] = {
		[EB_UPDATE_NONE] = "",
		[EB_UPDATE_TRIAL] = ", on trial",
		[EB_UPDATE_READY] = "; a new one starts with the next restart",
	};
	struct eb_update_view v;

	if (argc > 1 && strcmp(argv[1], "take") == 0) {
		int ret = eb_update_take();

		if (ret != 0) {
			shell_error(sh, "there is none that can be used (%d)", ret);
			return ret;
		}
	} else if (argc > 1 && strcmp(argv[1], "keep") == 0) {
		eb_update_keep();
	} else if (argc > 1) {
		shell_error(sh, "take or keep");
		return -EINVAL;
	}
	eb_update_get(&v);
	shell_print(sh, "firmware %d.%d.%d, build %08x%s", EB_FIRMWARE_VERSION >> 16,
		    EB_FIRMWARE_VERSION >> 8 & 0xff, EB_FIRMWARE_VERSION & 0xff, v.build,
		    states[v.state]);
	return 0;
}

static int cmd_restart(const struct shell *sh, size_t argc, char **argv)
{
	ARG_UNUSED(sh);
	ARG_UNUSED(argc);
	ARG_UNUSED(argv);
	eb_update_restart();
	return 0;
}

#endif

static int cmd_servo_get(const struct shell *sh, size_t argc, char **argv)
{
	int j = parse_joint(sh, argv[1]);
	float angle;
	int ret;

	ARG_UNUSED(argc);
	if (j < 0) {
		return -EINVAL;
	}
	ret = eb_servo_command(eb_joints[j].i2c_addr, EB_SERVO_OP_GET_ANGLE, 0.0f, &angle);
	if (ret != 0) {
		shell_error(sh, "no answer (%d)", ret);
		return ret;
	}
	shell_print(sh, "joint %d (%s): servo %.2f, model %.2f", j + 1, eb_joints[j].name,
		    (double)angle, (double)eb_joint_servo_to_model(&eb_joints[j], angle));
	return 0;
}

static int cmd_servo_set(const struct shell *sh, size_t argc, char **argv)
{
	int j = parse_joint(sh, argv[1]);
	float reply;
	int ret;

	ARG_UNUSED(argc);
	if (j < 0) {
		return -EINVAL;
	}
	ret = eb_servo_command(eb_joints[j].i2c_addr, EB_SERVO_OP_SET_ANGLE,
			       strtof(argv[2], NULL), &reply);
	if (ret != 0) {
		shell_error(sh, "no answer (%d)", ret);
		return ret;
	}
	shell_print(sh, "joint %d now at %.2f", j + 1, (double)reply);
	return 0;
}

static int cmd_servo_enable(const struct shell *sh, size_t argc, char **argv)
{
	int j = parse_joint(sh, argv[1]);
	int ret;

	ARG_UNUSED(argc);
	if (j < 0) {
		return -EINVAL;
	}
	ret = eb_servo_enable(eb_joints[j].i2c_addr, strtol(argv[2], NULL, 10) != 0);
	if (ret != 0) {
		shell_error(sh, "no answer (%d)", ret);
	}
	return ret;
}

static const struct {
	const char *name;
	uint8_t opcode;
} config_items[] = {
	{ "kp", EB_SERVO_OP_SET_KP },
	{ "ki", EB_SERVO_OP_SET_KI },
	{ "kv", EB_SERVO_OP_SET_KV },
	{ "kd", EB_SERVO_OP_SET_KD },
	{ "torque", EB_SERVO_OP_SET_TORQUE_LIMIT },
	{ "init", EB_SERVO_OP_SET_INIT_ANGLE },
};

static int cmd_servo_config(const struct shell *sh, size_t argc, char **argv)
{
	int j = parse_joint(sh, argv[1]);
	uint8_t addr;
	int ret = -EINVAL;

	ARG_UNUSED(argc);
	if (j < 0) {
		return -EINVAL;
	}
	addr = eb_joints[j].i2c_addr;

	if (strcmp(argv[2], "id") == 0) {
		int to = parse_joint(sh, argv[3]);

		if (to < 0) {
			return -EINVAL;
		}
		ret = eb_servo_set_id(addr, eb_joints[to].i2c_addr << 1);
		if (ret == 0) {
			shell_print(sh, "joint %d now answers as joint %d", j + 1, to + 1);
		}
	} else {
		for (size_t i = 0; i < ARRAY_SIZE(config_items); i++) {
			if (strcmp(argv[2], config_items[i].name) == 0) {
				ret = eb_servo_command(addr, config_items[i].opcode,
						       strtof(argv[3], NULL), NULL);
				break;
			}
		}
		if (ret == -EINVAL) {
			shell_error(sh, "item: id kp ki kv kd torque init");
			return ret;
		}
	}
	if (ret != 0) {
		shell_error(sh, "no answer (%d)", ret);
	}
	/* The servo writes its flash after a config command; give it time,
	 * as the original does (HAL_Delay(500)). */
	k_msleep(500);
	return ret;
}

#ifdef CONFIG_EB_LIFE

static int no_host(const struct shell *sh)
{
	const struct eb_robot *r = eb_stream_robot();

	if (r == NULL || !r->alone) {
		shell_error(sh, "a program on the PC has the display");
		return -EBUSY;
	}
	return 0;
}

static int cmd_face(const struct shell *sh, size_t argc, char **argv)
{
	struct eb_solo_view v;
	int look = 0;

	if (no_host(sh) != 0) {
		return -EBUSY;
	}
	if (argc > 1) {
		while (look < EB_LOOKS && strcmp(argv[1], eb_look_name(look)) != 0) {
			look++;
		}
		if (look == EB_LOOKS) {
			shell_fprintf(sh, SHELL_ERROR, "expressions:");
			for (look = 0; look < EB_LOOKS; look++) {
				shell_fprintf(sh, SHELL_ERROR, " %s", eb_look_name(look));
			}
			shell_fprintf(sh, SHELL_ERROR, "\n");
			return -EINVAL;
		}
		eb_solo_show(look);
		k_msleep(500);
	}
	eb_solo_get(&v);
	shell_print(sh, "%s%s: %u pictures, the last one drawn in %u us",
		    eb_look_name(v.face->look), v.dark ? " (display off)" : "", v.pictures, v.draw_us);
	return 0;
}

#ifdef CONFIG_EB_CARD

/* What the card's clips are for. */
static const char *kind(int event)
{
	return event == EB_EVENT_NONE ? "other" : eb_senses_name(event);
}

static int cmd_card(const struct shell *sh, size_t argc, char **argv)
{
	struct eb_card_view v;

	eb_card_get(&v);
	if (argc > 1 && strcmp(argv[1], "test") == 0) {
		uint32_t write_us, read_us;
		int ret = eb_card_test(&write_us, &read_us);

		if (ret != 0) {
			shell_error(sh, ret == -ENODEV ? "no card, or not one with a FAT file system" :
				    ret == -EILSEQ ? "the card does not give back what it is given" :
				    "the card does not take it (%d)", ret);
			return ret;
		}
		shell_print(sh, "ok: %u KB written at %u KB/s, and read back at %u KB/s",
			    EB_CARD_TEST_KB, EB_CARD_TEST_KB * 1000000 / MAX(write_us, 1),
			    EB_CARD_TEST_KB * 1000000 / MAX(read_us, 1));
		return 0;
	}
	if (argc > 1) {
		int event = 0;

		while (event < EB_EVENTS && strcmp(argv[1], kind(event)) != 0) {
			event++;
		}
		if (event == EB_EVENTS || v.clips[event] == 0) {
			shell_error(sh, "no such clip");
			return -ENOENT;
		}
		if (no_host(sh) != 0) {
			return -EBUSY;
		}
		eb_solo_play(event);
		return 0;
	}
	if (!v.mounted) {
		shell_print(sh, "no card, or not one with a FAT file system");
		return 0;
	}
	shell_print(sh, "a card of %u MB, %u MB free; its clips:", v.size_kb / 1024,
		    v.free_kb / 1024);
	for (int i = 0; i < EB_EVENTS; i++) {
		if (v.clips[i] != 0) {
			shell_print(sh, "%s: %u", kind(i), v.clips[i]);
		}
	}
	if (v.read_us != 0) {
		shell_print(sh, "the last one: %u KB at %u KB/s", v.read / 1024,
			    (uint32_t)((uint64_t)v.read * 1000000 / 1024 / v.read_us));
	}
	return 0;
}

#endif

/* The face is drawn all the time, so it is the one that fills the display. */
static int cmd_lcd_fill(const struct shell *sh, size_t argc, char **argv)
{
	ARG_UNUSED(argc);
	if (no_host(sh) != 0) {
		return -EBUSY;
	}
	eb_solo_fill(strtoul(argv[1], NULL, 16));
	return 0;
}

#else

static int cmd_lcd_fill(const struct shell *sh, size_t argc, char **argv)
{
	static uint8_t line[EB_LCD_W * EB_BYTES_PER_PIXEL];
	uint32_t rgb = strtoul(argv[1], NULL, 16);
	int ret = 0;

	ARG_UNUSED(argc);
	for (int x = 0; x < EB_LCD_W; x++) {
		line[3 * x] = (rgb >> 16) & 0xff;
		line[3 * x + 1] = (rgb >> 8) & 0xff;
		line[3 * x + 2] = rgb & 0xff;
	}
	for (int y = 0; y < EB_LCD_H && ret == 0; y++) {
		ret = eb_display_write(line, sizeof(line), y != 0);
		if (ret == 0) {
			ret = eb_display_wait(K_MSEC(CONFIG_EB_LCD_TIMEOUT_MS));
		}
	}
	if (ret != 0) {
		shell_error(sh, "LCD write failed (%d)", ret);
	}
	return ret;
}

#endif

SHELL_STATIC_SUBCMD_SET_CREATE(eb_servo_cmds,
	SHELL_CMD_ARG(get, NULL, "<joint>", cmd_servo_get, 2, 0),
	SHELL_CMD_ARG(set, NULL, "<joint> <degrees>", cmd_servo_set, 3, 0),
	SHELL_CMD_ARG(enable, NULL, "<joint> <0|1>", cmd_servo_enable, 3, 0),
	SHELL_CMD_ARG(config, NULL, "<joint> <id|kp|ki|kv|kd|torque|init> <value>",
		      cmd_servo_config, 4, 0),
	SHELL_SUBCMD_SET_END);

SHELL_STATIC_SUBCMD_SET_CREATE(eb_lcd_cmds,
	SHELL_CMD_ARG(fill, NULL, "<rrggbb>", cmd_lcd_fill, 2, 0),
	SHELL_SUBCMD_SET_END);

/* The commands of the parts that are not in this firmware. */
#ifndef CONFIG_EB_SENSES
#define cmd_senses NULL
#endif
#ifndef CONFIG_EB_LIFE
#define cmd_face NULL
#endif
#ifndef CONFIG_EB_CARD
#define cmd_card NULL
#endif
#ifndef CONFIG_EB_UPDATE
#define cmd_update NULL
#define cmd_restart NULL
#endif

SHELL_STATIC_SUBCMD_SET_CREATE(eb_cmds,
	SHELL_CMD(status, NULL, "Stream counters and joints", cmd_status),
	SHELL_COND_CMD(CONFIG_EB_SENSES, senses, NULL, "The gesture and motion sensors", cmd_senses),
	SHELL_CMD(servo, &eb_servo_cmds, "Servo bus", NULL),
	SHELL_CMD(lcd, &eb_lcd_cmds, "LCD", NULL),
	SHELL_COND_CMD_ARG(CONFIG_EB_LIFE, face, NULL, "[expression]", cmd_face, 1, 1),
	SHELL_COND_CMD_ARG(CONFIG_EB_CARD, card, NULL, "[event|other|test]", cmd_card, 1, 1),
	SHELL_COND_CMD_ARG(CONFIG_EB_UPDATE, update, NULL, "[take|keep]", cmd_update, 1, 1),
	SHELL_COND_CMD(CONFIG_EB_UPDATE, restart, NULL, "Restart the chip", cmd_restart),
	SHELL_CMD(watchdog, NULL, "Stop feeding the watchdog, to see it restart the chip",
		  cmd_watchdog),
	SHELL_SUBCMD_SET_END);

SHELL_CMD_REGISTER(eb, &eb_cmds, "ElectronBot", NULL);
