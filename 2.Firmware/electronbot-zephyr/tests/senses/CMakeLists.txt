# What the robot notices (senses.c, sensors.c) on native_sim, with emulated sensors.
cmake_minimum_required(VERSION 3.20.0)

set(FW ${CMAKE_CURRENT_LIST_DIR}/../..)
set(STREAM ${CMAKE_CURRENT_LIST_DIR}/../stream)
# The bindings of the panel and of the emulated servos.
list(APPEND DTS_ROOT ${FW} ${STREAM})

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(electronbot_head_senses_test C)

target_include_directories(app PRIVATE ${FW}/src ${STREAM}/src)
target_sources(app PRIVATE
  src/main.c
  src/chips.c
  src/world.c
  ${STREAM}/src/servo_emul.c
  ${FW}/src/protocol.c
  ${FW}/src/senses.c
  ${FW}/src/sensors.c
  ${FW}/src/servo_bus.c
  ${FW}/src/watchdog.c
)
