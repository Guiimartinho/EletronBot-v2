# A new firmware over USB (update.c) on native_sim, with the board's flash made up.
cmake_minimum_required(VERSION 3.20.0)

set(FW ${CMAKE_CURRENT_LIST_DIR}/../..)

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(electronbot_head_update_test C)

target_include_directories(app PRIVATE ${FW}/src)
target_sources(app PRIVATE src/main.c)
include(${FW}/src/update.cmake)
include(board.cmake)
