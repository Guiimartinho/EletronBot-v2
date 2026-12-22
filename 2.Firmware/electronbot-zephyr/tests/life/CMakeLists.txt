# The robot's own face and what it does by itself (face.c, life.c) on native_sim, compared
# with the Studio's.
cmake_minimum_required(VERSION 3.20.0)

set(FW ${CMAKE_CURRENT_LIST_DIR}/../..)

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(electronbot_head_life_test C)

# What the Studio draws and answers, from its own code.
set(GEN ${CMAKE_CURRENT_BINARY_DIR}/generated)
execute_process(
  COMMAND ${PYTHON_EXECUTABLE} ${CMAKE_CURRENT_LIST_DIR}/studio_reference.py ${GEN}
  RESULT_VARIABLE gen_result)
if(NOT gen_result EQUAL 0)
  message(FATAL_ERROR "studio_reference.py failed")
endif()

# All the expressions, as the firmware draws them (the file must exist, for the test to
# write in it).
set(FACES_PPM ${CMAKE_BINARY_DIR}/robot_faces.ppm)
file(WRITE ${FACES_PPM} "")

target_include_directories(app PRIVATE ${FW}/src ${GEN})
target_compile_definitions(app PRIVATE
  STUDIO_FACES="${GEN}/studio_faces.bin"
  FACES_PPM="${FACES_PPM}")
target_sources(app PRIVATE
  src/main.c
  ${FW}/src/face.c
  ${FW}/src/life.c
)
