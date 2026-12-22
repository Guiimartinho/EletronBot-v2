# west build --sysbuild (sysbuild.conf). The board is the one in this app's folder, for the
# bootloader too.
list(APPEND BOARD_ROOT ${APP_DIR})

find_package(Sysbuild REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(sysbuild LANGUAGES)
