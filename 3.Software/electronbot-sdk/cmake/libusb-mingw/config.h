/* libusb's config.h for MinGW: what its configure script defines when it
 * builds for Windows (see cmake/libusb.cmake). */
#define DEFAULT_VISIBILITY /**/
#define ENABLE_LOGGING 1
#define PLATFORM_WINDOWS 1
#define PRINTF_FORMAT(a, b) __attribute__ ((__format__ (__printf__, a, b)))
