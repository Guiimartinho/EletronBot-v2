# What is around the firmware in the tests of a new one: files from the tool that makes the real
# ones, the flash and the bootloader (src/board.h).
set(GENERATED_FIRMWARE ${CMAKE_CURRENT_BINARY_DIR}/generated/firmware)
execute_process(
  COMMAND ${PYTHON_EXECUTABLE} ${CMAKE_CURRENT_LIST_DIR}/make_firmware.py
          ${ZEPHYR_MCUBOOT_MODULE_DIR}/scripts/imgtool.py ${FW} ${GENERATED_FIRMWARE}
  RESULT_VARIABLE gen_result)
if(NOT gen_result EQUAL 0)
  message(FATAL_ERROR "make_firmware.py failed")
endif()

target_include_directories(app PRIVATE ${CMAKE_CURRENT_LIST_DIR}/src)
target_compile_definitions(app PRIVATE GENERATED_FIRMWARE="${GENERATED_FIRMWARE}/")
target_sources(app PRIVATE ${CMAKE_CURRENT_LIST_DIR}/src/board.c)
