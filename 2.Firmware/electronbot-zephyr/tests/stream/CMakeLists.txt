# The head firmware on native_sim with emulated LCD, servos and USB host.
cmake_minimum_required(VERSION 3.20.0)

set(FW ${CMAKE_CURRENT_LIST_DIR}/../..)
# The panel binding and vendor prefix live in the firmware folder.
list(APPEND DTS_ROOT ${FW})

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(electronbot_head_stream_test C)

# Reference data read from the original firmware's sources.
set(GEN ${CMAKE_CURRENT_BINARY_DIR}/generated)
execute_process(
  COMMAND ${PYTHON_EXECUTABLE} ${FW}/tests/legacy_reference.py --header ${GEN}/legacy_reference.h
  RESULT_VARIABLE gen_result)
if(NOT gen_result EQUAL 0)
  message(FATAL_ERROR "legacy_reference.py failed")
endif()

# The LCD image is written here (the file must exist; see gc9a01_emul.c).
set(LCD_PPM ${CMAKE_BINARY_DIR}/lcd_frame.ppm)
file(WRITE ${LCD_PPM} "")

target_include_directories(app PRIVATE
  ${FW}/src
  ${GEN}
  ${ZEPHYR_BASE}/subsys/usb/host
)
target_compile_definitions(app PRIVATE EB_LCD_PPM_PATH="${LCD_PPM}")

target_sources(app PRIVATE
  src/main.c
  src/host.c
  src/gc9a01_emul.c
  src/servo_emul.c
  ${FW}/src/display.c
  ${FW}/src/joints.c
  ${FW}/src/messages.c
  ${FW}/src/protocol.c
  ${FW}/src/robot.c
  ${FW}/src/senses.c
  ${FW}/src/servo_bus.c
  ${FW}/src/stream.c
  ${FW}/src/usb_link.c
  ${FW}/src/watchdog.c
)
target_sources_ifdef(CONFIG_EB_SAFETY app PRIVATE ${FW}/src/motion.c)
target_sources_ifdef(CONFIG_EB_LIFE app PRIVATE
  ${FW}/src/clip.c ${FW}/src/face.c ${FW}/src/life.c ${FW}/src/solo.c)
target_sources_ifdef(CONFIG_EB_CARD app PRIVATE ${FW}/src/card.c)
if(CONFIG_EB_UPDATE)
  include(${FW}/src/update.cmake)
  include(${FW}/tests/update/board.cmake)
endif()

# The host SDK's protocol code as the PC (sdk_link.c), so the SDK and the
# firmware are checked against each other. Its headers stay out of the other
# sources: the SDK and the firmware define the same names (EB_EP_OUT, ...).
set(SDK ${FW}/../../3.Software/electronbot-sdk)
set(SDK_SOURCES src/sdk_link.c ${SDK}/src/eb_protocol.c)
set_source_files_properties(${SDK_SOURCES} PROPERTIES
  INCLUDE_DIRECTORIES "${SDK}/include;${SDK}/src"
  COMPILE_DEFINITIONS EB_STATIC)
target_sources(app PRIVATE ${SDK_SOURCES})
