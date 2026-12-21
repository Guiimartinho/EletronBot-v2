/*
 * Start-up in the original's order (Main() in main1.cpp): the settings, the
 * motor and controller from them, the I2C target, a 10 ms pause, then the
 * control loop at 200 Hz (TIM14 in the original).
 */
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>

#include "app.h"
#include "config.h"
#include "i2c_target.h"
#include "motor.h"
#include "pot.h"
#include "servo.h"

LOG_MODULE_REGISTER(sd_app, LOG_LEVEL_INF);

/* The original's loop is a hardware timer at exactly 200 Hz; the kernel
 * timer used here must give the same period, in whole ticks. */
BUILD_ASSERT(CONFIG_SYS_CLOCK_TICKS_PER_SEC % SD_CONTROL_HZ == 0,
	     "the control period must be a whole number of kernel ticks");

#define CONTROL_STACK_SIZE 1024
#define CONTROL_PRIORITY   K_PRIO_COOP(2)

static K_THREAD_STACK_DEFINE(control_stack, CONTROL_STACK_SIZE);
static struct k_thread control_thread;
static K_TIMER_DEFINE(control_timer, NULL, NULL);

static void control_loop(void *p1, void *p2, void *p3)
{
	ARG_UNUSED(p1);
	ARG_UNUSED(p2);
	ARG_UNUSED(p3);

	for (;;) {
		k_timer_status_sync(&control_timer);
		sd_servo_tick();
	}
}

int sd_app_start(void)
{
	int ret;

	LOG_INF("ServoDrive (Zephyr)");

	ret = sd_config_load();
	if (ret != 0) {
		LOG_WRN("settings unavailable (%d): defaults, not stored", ret);
	}
	sd_servo_init(&sd_config);

	ret = sd_motor_init();
	if (ret == 0) {
		ret = sd_pot_init();
	}
	if (ret == 0) {
		ret = sd_i2c_target_start(sd_config.node_id);
	}
	if (ret != 0) {
		LOG_ERR("start-up failed (%d)", ret);
		return ret;
	}
	k_msleep(10);

	k_thread_create(&control_thread, control_stack, K_THREAD_STACK_SIZEOF(control_stack),
			control_loop, NULL, NULL, NULL, CONTROL_PRIORITY, 0, K_NO_WAIT);
	k_thread_name_set(&control_thread, "control");
	k_timer_start(&control_timer, K_USEC(USEC_PER_SEC / SD_CONTROL_HZ),
		      K_USEC(USEC_PER_SEC / SD_CONTROL_HZ));

	LOG_INF("address 0x%02x, set point %.1f", sd_i2c_target_address(),
		(double)sd_servo.dce.set_point_pos);
	return 0;
}
