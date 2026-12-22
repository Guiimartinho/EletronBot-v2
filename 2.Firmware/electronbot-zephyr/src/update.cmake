# update.c, with the bootloader's SHA-256. (The tests take it from here too.)
set(TINYCRYPT ${ZEPHYR_MCUBOOT_MODULE_DIR}/ext/tinycrypt/lib)
target_include_directories(app PRIVATE ${TINYCRYPT}/include)
target_sources(app PRIVATE
  ${CMAKE_CURRENT_LIST_DIR}/update.c
  ${TINYCRYPT}/source/sha256.c
  ${TINYCRYPT}/source/utils.c
)
