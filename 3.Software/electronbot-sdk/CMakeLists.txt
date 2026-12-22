# ElectronBot host SDK: the library (electronbot.dll, libelectronbot.so,
# libelectronbot.dylib).
#
#   cmake -B build
#   cmake --build build --config Release
#
# Windows: Visual Studio 2019 or later, or MinGW-w64; libusb is built here
# from its pinned source. Linux: gcc or clang and libusb-1.0-0-dev.
cmake_minimum_required(VERSION 3.20)
project(electronbot VERSION 1.0.0 LANGUAGES C)

option(EB_WITH_LIBUSB "The USB transport, on libusb-1.0" ON)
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

# The same code as a static library, for programs that link the SDK in (the
# target defines EB_STATIC for them).
add_library(electronbot_static STATIC ${EB_SOURCES})
eb_library(electronbot_static PUBLIC)
target_compile_definitions(electronbot_static PUBLIC EB_STATIC)

include(GNUInstallDirs)
install(TARGETS electronbot
  RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR}
  LIBRARY DESTINATION ${CMAKE_INSTALL_LIBDIR}
  ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR})
install(FILES include/electronbot.h DESTINATION ${CMAKE_INSTALL_INCLUDEDIR})
