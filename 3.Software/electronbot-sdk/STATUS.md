# Host SDK - status

## Verified

| What | Where | Result |
|------|-------|--------|
| Build with Visual Studio 2022 (MSVC 19.44, x64) | Windows 10 22H2 | No warnings at `/W4`; `electronbot.dll` imports only `KERNEL32.dll` |
| Build with MinGW-w64 (GCC 15.2, UCRT) | Windows 10 22H2 | No warnings at `-Wall -Wextra` |
| Build with GCC 14 and the system's libusb 1.0.28 | Debian 13 (the CI) | Coverage build |
| Cross-compile with MinGW-w64 (GCC 14) | Debian 13 (the CI) | `electronbot.dll` imports only `KERNEL32.dll` and `msvcrt.dll` |
| `ctest`: protocol, robot handle, USB transport, exports, `electronbot-cli` | All four builds above | All pass |
| The USB transport (`src/eb_usb.c`): which device is the robot, opening it, transfers, a robot that restarts | `ctest`, with a stand-in for libusb | Each failure has its error and its explanation; whatever is taken is given back; another robot, in another socket, is not taken for the one that restarts |
| The CI's cross-compiled DLL and `electronbot-cli.exe` | Windows 10 22H2 | Checksums match; the Python tests and the CLI pass with them |
| Python binding tests | Windows 10 (Python 3.11) with each Windows build; Debian 13 (Python 3.13) | All pass |
| The protocol code (`src/eb_protocol.c`) as the PC of our head firmware's stream test | The CI: the firmware on `native_sim`, a virtual USB bus, emulated LCD and servos | Frames reach the LCD, set-points the servos, the joints come back; the firmware drops nothing |
| Messages to the robot: its firmware's version, its card, clips that are listed, sent and removed | `ctest` and the Python tests, against the emulated robot; the protocol code against our firmware on a virtual USB bus, with a card (the CI) | A clip gets to the card and the firmware shows it, pixel by pixel. An old firmware, no card, a full one, a wrong name and a robot that goes away half way each have their error |
| A new firmware for the robot | `ctest` and the Python tests, against the emulated robot, with files from the bootloader's own tool; the protocol code against our firmware on a virtual USB bus (the CI) | The robot ends with the new one, or with the one it had and an error that says why: a damaged file, one for another board, a robot with no bootloader, a flash that fails, a new firmware that does not work, a robot that does not come back |
| `python/ebclip.py`: images, animations and videos to clips | Its tests; the firmware's own reader (the CI) | What comes out is what went in, in the display's colours |
| libusb finds no robot and says so | Windows 10 (`electronbot-cli check`), the CI container (no USB) | `EB_ERR_NOT_FOUND` with an explanation |
| Coverage of `src/` by the C tests | The CI | 97% of lines, all of the functions |

## Not verified yet

- **With a real robot**: no board yet. With the real libusb, the USB transport
  (`src/eb_usb.c`) has run as far as finding no robot. The rest of it (open, claim,
  bulk transfers, unplugging, a robot that restarts) has run with the stand-in only.
- **macOS**: not built.
- The frame rate the robot reaches through this SDK, how long a clip takes to get to a real card,
  and how long an update takes.
