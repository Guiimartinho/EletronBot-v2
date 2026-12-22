# ElectronBot host SDK: the library (electronbot.dll, libelectronbot.so,
# libelectronbot.dylib), the electronbot-cli tool and the tests.
#
#   cmake -B build
#   cmake --build build --config Release
#   ctest --test-dir build -C Release
#
# Windows: Visual Studio 2019 or later, or MinGW-w64; libusb is built here
# from its pinned source. Linux: gcc or clang and libusb-1.0-0-dev.
cmake_minimum_required(VERSION 3.20)
project(electronbot VERSION 1.4.0 LANGUAGES C)

option(EB_WITH_LIBUSB "The USB transport, on libusb-1.0" ON)
option(EB_BUILD_TESTS "The tests (ctest)" ON)
option(EB_BUILD_CLI "The electronbot-cli tool" ON)
option(EB_COVERAGE "Measure the tests' coverage (gcc and clang)" OFF)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
# MSVC: the C runtime linked in, so the DLL runs with no redistributable.
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release)
endif()

if(EB_COVERAGE)
  add_compile_options(--coverage -O0)
  add_link_options(--coverage)
endif()

if(EB_WITH_LIBUSB)
  include(cmake/libusb.cmake)
endif()

set(EB_SOURCES
  src/eb_protocol.c
  src/eb_robot.c
  src/eb_firmware.c
  src/eb_loopback.c
  src/eb_compat.c)
if(EB_WITH_LIBUSB)
  list(APPEND EB_SOURCES src/eb_usb.c)
endif()

# What both builds of the library share.
function(eb_library target scope)
  target_include_directories(${target} PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include
                                       PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/src)
  if(MSVC)
    target_compile_options(${target} PRIVATE /W4)
    target_compile_definitions(${target} PRIVATE _CRT_SECURE_NO_WARNINGS)
  else()
    target_compile_options(${target} PRIVATE -Wall -Wextra)
  endif()
  if(EB_WITH_LIBUSB)
    target_compile_definitions(${target} ${scope} EB_WITH_LIBUSB)
    target_link_libraries(${target} ${scope} ${EB_LIBUSB_TARGET})
  endif()
  if(NOT WIN32)
    find_package(Threads REQUIRED)
    target_link_libraries(${target} ${scope} Threads::Threads)
  endif()
endfunction()

# The library programs load: only the eb_* and AHK_* functions are exported.
add_library(electronbot SHARED ${EB_SOURCES})
eb_library(electronbot PRIVATE)
target_compile_definitions(electronbot PRIVATE EB_BUILDING_DLL)
set_target_properties(electronbot PROPERTIES
  C_VISIBILITY_PRESET hidden
  VERSION ${PROJECT_VERSION}
  SOVERSION ${PROJECT_VERSION_MAJOR})
if(WIN32)
  # electronbot.dll from MinGW too, not libelectronbot.dll.
  set_target_properties(electronbot PROPERTIES PREFIX "")
endif()
if(MINGW)
  target_link_options(electronbot PRIVATE -static-libgcc)
endif()

# The same code as a static library: for the tests, the tool and programs
# that link the SDK in (the target defines EB_STATIC for them).
add_library(electronbot_static STATIC ${EB_SOURCES})
eb_library(electronbot_static PUBLIC)
target_compile_definitions(electronbot_static PUBLIC EB_STATIC)

if(EB_BUILD_CLI)
  add_executable(electronbot-cli tools/electronbot-cli.c)
  target_link_libraries(electronbot-cli PRIVATE electronbot_static)
  if(MINGW)
    target_link_options(electronbot-cli PRIVATE -static-libgcc)
  endif()
endif()

if(EB_BUILD_TESTS)
  enable_testing()
  foreach(name protocol robot)
    add_executable(test_${name} tests/test_${name}.c)
    target_link_libraries(test_${name} PRIVATE electronbot_static)
    target_include_directories(test_${name} PRIVATE src)
    add_test(NAME ${name} COMMAND test_${name})
  endforeach()
  if(EB_WITH_LIBUSB)
    # The USB transport with a libusb of the test's own: only its header is the real one.
    add_executable(test_usb tests/test_usb.c src/eb_usb.c)
    target_include_directories(test_usb PRIVATE include src
      $<TARGET_PROPERTY:${EB_LIBUSB_TARGET},INTERFACE_INCLUDE_DIRECTORIES>)
    target_compile_definitions(test_usb PRIVATE EB_STATIC $<$<BOOL:${MSVC}>:_CRT_SECURE_NO_WARNINGS>)
    add_test(NAME usb COMMAND test_usb)
  endif()
  # Through the shared library, as programs see it.
  add_executable(test_exports tests/test_exports.c)
  target_link_libraries(test_exports PRIVATE electronbot)
  add_test(NAME exports COMMAND test_exports)
  if(EB_BUILD_CLI)
    add_test(NAME cli_check COMMAND electronbot-cli --robot loopback check)
    add_test(NAME cli_pattern COMMAND electronbot-cli --robot loopback pattern 30)
    add_test(NAME cli_senses COMMAND electronbot-cli --robot loopback senses 2)
    set_tests_properties(cli_senses PROPERTIES PASS_REGULAR_EXPRESSION
      "standing still.*wave.*picked up.*in somebody's hands.*put down")
    add_test(NAME cli_clips COMMAND electronbot-cli --robot loopback clips)
    set_tests_properties(cli_clips PROPERTIES PASS_REGULAR_EXPRESSION "a card of 256.0 MB.*0 clips")
    add_test(NAME cli_make_clip COMMAND test_robot --clip ${CMAKE_CURRENT_BINARY_DIR}/shaken-2.ebc)
    set_tests_properties(cli_make_clip PROPERTIES FIXTURES_SETUP clip)
    add_test(NAME cli_send COMMAND electronbot-cli --robot loopback send ${CMAKE_CURRENT_BINARY_DIR}/shaken-2.ebc)
    set_tests_properties(cli_send PROPERTIES FIXTURES_REQUIRED clip PASS_REGULAR_EXPRESSION
      "ok: shaken-2.ebc, 1.3 KB.*shaken-2.ebc +1.3 KB +shaken.*1 clip")
    add_test(NAME cli_send_as COMMAND electronbot-cli --robot loopback send ${CMAKE_CURRENT_BINARY_DIR}/shaken-2.ebc party.ebc)
    set_tests_properties(cli_send_as PROPERTIES FIXTURES_REQUIRED clip PASS_REGULAR_EXPRESSION
      "party.ebc +1.3 KB +now and then")
    add_test(NAME cli_remove COMMAND electronbot-cli --robot loopback remove party.ebc)
    set_tests_properties(cli_remove PROPERTIES PASS_REGULAR_EXPRESSION "FAIL: no such clip on the card: party.ebc")
    add_test(NAME cli_make_firmware COMMAND test_robot --firmware ${CMAKE_CURRENT_BINARY_DIR}/new.bin)
    set_tests_properties(cli_make_firmware PROPERTIES FIXTURES_SETUP firmware)
    add_test(NAME cli_update COMMAND electronbot-cli --robot loopback update ${CMAKE_CURRENT_BINARY_DIR}/new.bin)
    set_tests_properties(cli_update PROPERTIES FIXTURES_REQUIRED firmware PASS_REGULAR_EXPRESSION
      "the robot has 3.2.0.*sending it 3.14.15, 89.0 KB.*ok: the robot runs 3.14.15")
    add_test(NAME cli_update_with_a_clip COMMAND electronbot-cli --robot loopback update ${CMAKE_CURRENT_BINARY_DIR}/shaken-2.ebc)
    set_tests_properties(cli_update_with_a_clip PROPERTIES FIXTURES_REQUIRED clip PASS_REGULAR_EXPRESSION
      "FAIL: invalid argument: that is not a firmware")
    add_test(NAME cli_update_with_nothing COMMAND electronbot-cli --robot loopback update nowhere.bin)
    set_tests_properties(cli_update_with_nothing PROPERTIES PASS_REGULAR_EXPRESSION "FAIL: cannot read nowhere.bin")
    foreach(bad "send" "remove" "update" "clips;now" "pattern;x" "dance" "check;3" "send;a;b;c")
      string(REPLACE ";" "_" name "cli_usage_${bad}")
      add_test(NAME ${name} COMMAND electronbot-cli --robot loopback ${bad})
      set_tests_properties(${name} PROPERTIES PASS_REGULAR_EXPRESSION "usage: electronbot-cli")
    endforeach()
  endif()
  get_property(tests DIRECTORY PROPERTY TESTS)
  set_tests_properties(${tests} PROPERTIES TIMEOUT 60)
endif()

include(GNUInstallDirs)
install(TARGETS electronbot
  RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR}
  LIBRARY DESTINATION ${CMAKE_INSTALL_LIBDIR}
  ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR})
install(FILES include/electronbot.h DESTINATION ${CMAKE_INSTALL_INCLUDEDIR})
if(EB_BUILD_CLI)
  install(TARGETS electronbot-cli RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
endif()
