# The ServoDrive firmware on native_sim, in a closed loop: an emulated motor
# and potentiometer, and the head firmware's own servo bus code as the I2C
# controller that talks to it.
cmake_minimum_required(VERSION 3.20.0)

set(SD ${CMAKE_CURRENT_LIST_DIR}/../..)
set(HEAD ${SD}/../electronbot-zephyr)

# The electronbot,servodrive binding.
list(APPEND DTS_ROOT ${SD})

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(servodrive_control)

target_include_directories(app PRIVATE ${SD}/src ${HEAD}/src)
target_sources(app PRIVATE
  src/main.c
  src/plant.c
  src/pwm_capture.c
  ${SD}/src/app.c
  ${SD}/src/config.c
  ${SD}/src/dce.c
  ${SD}/src/i2c_target.c
  ${SD}/src/motor.c
  ${SD}/src/pot.c
  ${SD}/src/servo.c
  ${HEAD}/src/protocol.c
  ${HEAD}/src/servo_bus.c
  ${HEAD}/src/watchdog.c
)
