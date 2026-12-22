# ElectronBot head firmware (STM32F405 board: electronbot_f405)
cmake_minimum_required(VERSION 3.20.0)

# The board (boards/electronbot/electronbot_f405) lives in this folder.
list(APPEND BOARD_ROOT ${CMAKE_CURRENT_LIST_DIR})

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(electronbot_head C)

target_sources(app PRIVATE
  src/main.c
  src/display.c
  src/joints.c
  src/messages.c
  src/protocol.c
  src/robot.c
  src/senses.c
  src/servo_bus.c
  src/stream.c
  src/usb_link.c
  src/watchdog.c
)
target_sources_ifdef(CONFIG_EB_SAFETY app PRIVATE src/motion.c)
target_sources_ifdef(CONFIG_EB_SENSES app PRIVATE src/sensors.c)
target_sources_ifdef(CONFIG_EB_LIFE app PRIVATE src/clip.c src/face.c src/life.c src/solo.c)
target_sources_ifdef(CONFIG_EB_CARD app PRIVATE src/card.c)
target_sources_ifdef(CONFIG_EB_SHELL app PRIVATE src/shell.c)
if(CONFIG_EB_CARD AND CONFIG_SDMMC_STM32)
  target_sources(app PRIVATE src/card_driver.c)
  zephyr_ld_options(-Wl,--wrap=HAL_SD_ReadBlocks_DMA,--wrap=HAL_SD_GetCardState)
  # How long ST's driver waits for a card's data, at 24 MHz: 3 s, instead of 3 minutes.
  zephyr_compile_definitions(SDMMC_DATATIMEOUT=72000000U SDMMC_SWDATATIMEOUT=3000U)
endif()
if(CONFIG_EB_UPDATE)
  include(src/update.cmake)
endif()
