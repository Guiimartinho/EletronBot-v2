# ElectronBot host SDK

A C library that drives the robot from a computer: the image on its round
display and its six joints, over USB, on **Windows, Linux and macOS**. Any
language can call it: C and C++ directly, Python through the binding in
`python/`, C# with P/Invoke, AutoHotkey with `DllCall`.

It replaces the original `ElectronBotSDK-LowLevel`, which ran only on Windows,
needed the libusb-win32 driver from 2012 and OpenCV, and shipped as Debug
DLLs. The wire protocol is the original one, byte for byte, so this SDK also
drives a robot that still runs the original firmware.

## What is in it

| Path | What |
|------|------|
| `include/electronbot.h` | The C interface, documented |
| `src/eb_protocol.c` | The wire protocol (plain C, no OS calls) |
| `src/eb_robot.c` | The robot handle: the frame being prepared, a thread that sends frames |
| `src/eb_usb.c` | The USB transport, on libusb-1.0 |
| `src/eb_firmware.c` | What a [firmware file](#a-new-firmware) says of itself |
| `src/eb_loopback.c` | A robot emulated inside the SDK, for tests and demos without hardware |
| `src/eb_compat.c` | The original SDK's `AHK_*` functions, for programs written for it |
| `tools/electronbot-cli.c` | [`electronbot-cli`](#electronbot-cli): checks the link to the robot, looks after its card and updates its firmware |
| `python/electronbot.py` | The Python binding (ctypes; nothing to compile) |
| `python/ebclip.py` | Makes [clips](#clips) from pictures, animations and videos |
| `udev/70-electronbot.rules` | Linux: lets the user open the robot without root |
| `tests/` | The C tests (ctest) |
| `cmake/` | libusb for Windows, built from its pinned source; a MinGW-w64 toolchain for cross-compiling |

## Build

### Windows 10 and 11

You need CMake 3.20 or later and either Visual Studio 2019 or later (with
"Desktop development with C++") or MinGW-w64. CMake downloads libusb 1.0.30
(pinned, with its checksum) and builds it into the DLL, so `electronbot.dll`
needs no other DLL and no Visual C++ redistributable.

```bat
cd 3.Software\electronbot-sdk
cmake -B build
cmake --build build --config Release
ctest --test-dir build -C Release
```

Visual Studio puts `electronbot.dll` and `electronbot-cli.exe` in
`build\Release\`; MinGW with Ninja (`cmake -B build -G Ninja`) puts them in
`build\`. The CI also cross-compiles them on Linux; its report links them.

### Linux

```bash
sudo apt install build-essential cmake pkg-config libusb-1.0-0-dev   # Debian, Ubuntu
cd 3.Software/electronbot-sdk
cmake -B build
cmake --build build
ctest --test-dir build
```

This gives `build/libelectronbot.so` and `build/electronbot-cli`.

### macOS

`brew install cmake pkg-config libusb`, then the same commands as on Linux.
The CI does not build on macOS, so this is untested.

## Giving the program access to the robot

| System | What to do, once |
|--------|------------------|
| Windows | With our firmware ([`2.Firmware/electronbot-zephyr`](../../2.Firmware/electronbot-zephyr)), nothing: it asks Windows 10 and 11 for WinUSB itself. The original firmware describes itself as a serial port, and Windows takes it with its serial driver: bind WinUSB to it instead with [Zadig](https://zadig.akeo.ie/): *Options > List All Devices*, pick *ElectronBot@PZH* (USB ID 1001 8023), pick *WinUSB*, *Replace Driver*. |
| Linux | `sudo cp udev/70-electronbot.rules /etc/udev/rules.d/ && sudo udevadm control --reload-rules`, then plug the robot in again. With the original firmware the rule also keeps ModemManager away from it. |
| macOS | Nothing. |

When opening the robot fails, the SDK's error message says which of these is
missing (`eb_last_error()`, or the text of the Python exception).

## Use

C:

```c
#include "electronbot.h"

eb_robot *bot = eb_new();
if (eb_connect(bot, NULL) != EB_OK) {           /* the first robot on USB */
    fprintf(stderr, "%s\n", eb_last_error(bot));
    return 1;
}
float joints[EB_JOINT_COUNT] = { 0, 0, 0, 0, 0, 30 };   /* body turned 30 degrees */
eb_set_image(bot, rgb);                          /* 240 * 240 * 3 bytes, RGB, row by row */
eb_set_joints(bot, joints, 1);                   /* motors on */
eb_sync(bot);                                    /* returns at once */
...
eb_free(bot);                                    /* waits for the last frame, disconnects */
```

Python (add `3.Software/electronbot-sdk/python` to `sys.path`, or copy
`electronbot.py` next to your program):

```python
from electronbot import Robot

with Robot() as bot:
    bot.set_image(rgb)                    # bytes, or a 240x240x3 uint8 array
    bot.set_joints([0, 0, 0, 0, 0, 30])
    bot.sync()
    print(bot.joints())
    bot.set_hold(2)                       # if this program dies, go to rest in 2 s
    print(bot.health())                   # {"blocked": [], "missing": [], "parked": False}
    print(bot.senses())                   # {"event": "wave", "count": 1, "held": False, ...}
```

- One `eb_sync()` sends one frame: the image, the six set-points and the
  32-byte extra block. It waits for the frame before it, then returns, and the
  frame goes out from a background thread. The robot's display sets the pace:
  at 42 MHz its SPI link needs about 33 ms per frame, so expect up to about 30
  frames a second.
- The image and the set-points stay as they were set: a face set once shows in
  every frame.
- `eb_get_joints()` gives the measured angles as of the last frame. The robot
  moves after a whole frame, so a move shows in the frame after.
- `eb_set_hold()` says how long the robot holds its pose if your program ends or hangs; then
  it goes to rest until the next frame. `eb_get_health()` says which joints are blocked and
  which servos do not answer. Both need [this project's firmware](../../2.Firmware/electronbot-zephyr/README.md#protecting-the-robot);
  with the original one, the first does nothing and the second returns `EB_ERR_NOT_SUPPORTED`.
- `eb_get_senses()` says what the robot noticed, with this project's firmware too: a hand that
  passes, comes near, goes round or waves, and somebody who lifts it, shakes it or puts it down
  ([how it knows](../../2.Firmware/electronbot-zephyr/README.md#what-it-notices)). The count goes
  up by one with each, so two waves in a row are two. It also says whether somebody has the robot
  in their hands, how it leans, and whether the two sensors answer. `eb_loopback_notice()` has
  the emulated robot notice something.
- `eb_get_firmware()` gives the version of this project's firmware, from 3.1 on.
- The joints, in degrees, with the ranges the firmware moves them in. Left and
  right are the robot's own.

  | Joint | | Range |
  |-------|-|-------|
  | j1 | head pitch | -15 to 15 |
  | j2 | left arm roll (opens the arm) | 0 to 30 |
  | j3 | left arm pitch (lifts the arm) | -20 to 180 |
  | j4 | right arm roll | 0 to 30 |
  | j5 | right arm pitch | -20 to 180 |
  | j6 | body yaw | -90 to 90 |

  The firmware ignores a set-point outside its joint's range: that joint stays
  where it was. The numbering is the original firmware's; the comments of the
  original AutoHotkey demos swap j3 and j5 (j3 "right arm lift").

  Above 130 degrees of pitch, keep an arm opened by 15 degrees of roll or more: in
  the CAD model a closed one reaches into the head (by 2 mm at 180). This project's
  firmware sees to it; the original one does not, and neither does the SDK.

### Clips

A clip is a picture or an animation that the robot shows
[by itself](../../2.Firmware/electronbot-zephyr/README.md#on-its-own), from the microSD card in its
head. `ebclip.py` makes them, with numpy and pillow (and opencv-python, for videos):

```bash
python python/ebclip.py party.gif wave.ebc      # for when somebody waves
electronbot-cli send wave.ebc
```

```python
import ebclip
from electronbot import Robot

with Robot() as bot:
    bot.send_clip("wave.ebc", ebclip.convert("party.gif"))
    print(bot.clips())                    # [{"name": "wave.ebc", "size": 49058, "event": "wave"}]
    print(bot.card())                     # {"size": 31162368, "free": 31162304}, in KB
    bot.remove_clip("wave.ebc")
```

- The name says when the robot shows it: `wave.ebc`, `wave-2.ebc` and so on answer a wave, and
  there is one like it for each thing it notices (`electronbot-cli senses` names them); any other
  name is for now and then. It has up to 55 characters: letters without accents, digits, spaces and `_-.()`.
- In C: `eb_send_clip()`, `eb_list_clips()`, `eb_remove_clip()` and `eb_get_card()`. They wait for
  the robot. Another thread's frames go on meanwhile, and it can ask `eb_send_progress()`
  how much has gone.
- A video becomes 30 pictures a second and at most 1500 pictures, 50 seconds. One with much
  movement takes about 2 MB for each second.
- They need this project's firmware, 3.1 or later; with an older one, or the original, they return
  `EB_ERR_NOT_SUPPORTED`, and with no card, `EB_ERR_NO_CARD`.

### A new firmware

The robot [changes its own firmware](../../2.Firmware/electronbot-zephyr/README.md#a-new-firmware-over-usb),
through the cable that it is on. The file is the one that the firmware's build makes for this,
`zephyr.signed.bin`:

```bash
electronbot-cli update zephyr.signed.bin
```

```python
import electronbot

data = open("zephyr.signed.bin", "rb").read()
print(electronbot.firmware_version(data))    # 3.3.0
with electronbot.Robot() as bot:
    bot.update(data)
    print(bot.firmware())                    # 3.3.0
```

- It returns when the robot has restarted and answers with the new one, in about half a minute.
  Another thread's frames go on until the restart, and wait for the end of it.
- `EB_ERR_INVALID`: the file is damaged, too large, or for another board, and nothing changed.
  `EB_ERR_FIRMWARE`: the new one did not work, and the robot is back with the one it had, in about
  3 minutes. `EB_ERR_TIMEOUT`: the robot did not come back in 4; take the cable out and put it in again.
- In C: `eb_update()`, and `eb_firmware_file()` for the version in a file. Another thread can ask
  `eb_send_progress()` how much has gone; from 1 on, the robot is restarting.
- The robot needs this project's firmware, 3.2 or later, put in it with its bootloader. Otherwise
  it is `EB_ERR_NOT_SUPPORTED`.

### Which robot

`eb_connect(bot, where)`, `Robot(where)` and `electronbot-cli --robot where`
take:

| `where` | The robot |
|---------|-----------|
| `usb` | The first robot on USB (VID 0x1001, PID 0x8023) |
| `usb:VVVV:PPPP` | The first USB device with this VID and PID (hex) |
| `loopback` | A robot emulated inside the SDK. It answers like the firmware and keeps the last frame it got; no hardware. Its card, of 256 MB, is empty each time |
| none | `$ELECTRONBOT_ROBOT` if it is set, otherwise `usb` |

`$ELECTRONBOT_ROBOT` also points programs that cannot choose, such as those
written for the original SDK, at another robot.

### electronbot-cli

```text
electronbot-cli check              one black frame, motors off; prints the firmware's version and the joints
electronbot-cli pattern [FRAMES]   colour bars with a moving line (150 frames by default)
electronbot-cli senses [SECONDS]   what the robot notices, as it happens (30 s by default)
electronbot-cli clips              what is on its card
electronbot-cli send FILE [NAME]   puts a clip there, with its own name or this one
electronbot-cli remove NAME        and takes one off
electronbot-cli update FIRMWARE    puts a new firmware in the robot
  --robot WHERE                    as above
  --enable                         motors on, holding every joint at 0 degrees
```

It exits with 0 when the robot did it, 1 when it could not (for `senses`, when a sensor
does not answer), 2 when there is no robot, and 3 when the command makes no sense.

## Coming from the original SDK

- The functions of its AutoHotkey build are all here, with the same signatures
  (`AHK_New`, `AHK_Connect`, `AHK_SetImageSrc_MatData`, `AHK_Sync`,
  `AHK_GetJointAngles`, ...), except `AHK_SetImageSrc_Path`, which needed
  OpenCV: read the image yourself and pass its pixels. Use `electronbot.dll` in
  place of `ElectronBotSDK-LowLevel.dll`.
- The C++ class `ElectronLowLevel` is not: call the C interface from C++.
- A robot that stops answering ends the frame with `EB_ERR_TIMEOUT` after
  2 seconds; the original waited forever. A robot unplugged gives
  `EB_ERR_DISCONNECTED`.
- The image no longer alternates with black when it is set only once.

## Tests

`ctest` runs:

- `test_protocol`: the transfers of a frame, in the order and sizes of the
  original SDK, messages between the frames, and what happens when the robot is
  late, answers oddly, fails or goes away;
- `test_robot`: the robot handle against the emulated robot and against
  transports that hold, time out or disconnect;
- `test_usb`: the USB transport with a stand-in for libusb: which device is the robot, what each
  failure becomes, and finding the robot again, in the same socket, after it restarts;
- `test_exports`: the shared library as programs load it, the `AHK_*` functions
  included;
- `electronbot-cli` against the emulated robot.

`python -m pytest 3.Software/electronbot-sdk` tests the clips, and the Python
binding against the real library: the one in `$ELECTRONBOT_SDK`, or else one it
builds with CMake.

[STATUS.md](STATUS.md) lists what is verified.
