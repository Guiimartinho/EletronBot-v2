# libusb-1.0, for the USB transport. Sets EB_LIBUSB_TARGET.
#
# Windows (MSVC or MinGW, native or cross): built here from its release
# source, pinned and checksummed, as a static library, so electronbot.dll
# needs no other DLL. Set FETCHCONTENT_SOURCE_DIR_LIBUSB_SRC to an unpacked
# copy of the same release to build offline.
#
# Elsewhere: the system's, through pkg-config (Debian and Ubuntu:
# apt install libusb-1.0-0-dev pkg-config; macOS: brew install libusb).

set(EB_LIBUSB_VERSION 1.0.30)
set(EB_LIBUSB_SHA256 fea36f34f9156400209595e300840767ab1a385ede1dc7ee893015aea9c6dbaf)

if(WIN32)
  include(FetchContent)
  FetchContent_Declare(libusb_src
    URL https://github.com/libusb/libusb/releases/download/v${EB_LIBUSB_VERSION}/libusb-${EB_LIBUSB_VERSION}.tar.bz2
    URL_HASH SHA256=${EB_LIBUSB_SHA256}
    DOWNLOAD_EXTRACT_TIMESTAMP TRUE
    # No CMakeLists.txt there: only unpack it.
    SOURCE_SUBDIR no-cmake)
  FetchContent_MakeAvailable(libusb_src)

  set(src ${libusb_src_SOURCE_DIR}/libusb)
  # The files of libusb's own Windows build (msvc/libusb_static.vcxproj).
  add_library(eb_libusb STATIC
    ${src}/core.c ${src}/descriptor.c ${src}/hotplug.c ${src}/io.c
    ${src}/strerror.c ${src}/sync.c
    ${src}/os/events_windows.c ${src}/os/threads_windows.c
    ${src}/os/windows_common.c ${src}/os/windows_usbdk.c ${src}/os/windows_winusb.c)
  target_include_directories(eb_libusb PUBLIC ${src})
  target_compile_definitions(eb_libusb PRIVATE
    _WIN32_WINNT=_WIN32_WINNT_VISTA _CRT_SECURE_NO_WARNINGS)
  if(MSVC)
    # libusb's own config.h for MSVC.
    target_include_directories(eb_libusb PRIVATE ${libusb_src_SOURCE_DIR}/msvc)
    target_compile_options(eb_libusb PRIVATE /W0)
  else()
    # What libusb's configure script defines for MinGW.
    target_include_directories(eb_libusb PRIVATE ${CMAKE_CURRENT_LIST_DIR}/libusb-mingw)
    target_compile_options(eb_libusb PRIVATE -w)
  endif()
  set_target_properties(eb_libusb PROPERTIES POSITION_INDEPENDENT_CODE ON)
  set(EB_LIBUSB_TARGET eb_libusb)
else()
  find_package(PkgConfig REQUIRED)
  pkg_check_modules(LIBUSB REQUIRED IMPORTED_TARGET libusb-1.0)
  set(EB_LIBUSB_TARGET PkgConfig::LIBUSB)
endif()
