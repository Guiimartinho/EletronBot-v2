# Clips from the microSD card (clip.c, card.c, solo.c) on native_sim, with a made-up card and
# a made-up display.
cmake_minimum_required(VERSION 3.20.0)

set(FW ${CMAKE_CURRENT_LIST_DIR}/../..)

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(electronbot_head_card_test C)

# The card, with clips from the converter that people use.
set(GEN ${CMAKE_CURRENT_BINARY_DIR}/generated)
execute_process(
  COMMAND ${PYTHON_EXECUTABLE} ${CMAKE_CURRENT_LIST_DIR}/make_card.py ${GEN}
  RESULT_VARIABLE gen_result)
if(NOT gen_result EQUAL 0)
  message(FATAL_ERROR "make_card.py failed")
endif()

target_include_directories(app PRIVATE ${FW}/src ${GEN})
target_compile_definitions(app PRIVATE GENERATED="${GEN}/")
target_sources(app PRIVATE
  src/fakes.c
  src/main.c
  ${FW}/src/card.c
  ${FW}/src/clip.c
  ${FW}/src/face.c
  ${FW}/src/life.c
  ${FW}/src/senses.c
  ${FW}/src/solo.c
)
