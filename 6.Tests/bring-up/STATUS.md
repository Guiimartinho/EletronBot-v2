# Phase 0 - Status

| Item | Status | Notes |
|---|---|---|
| Setup guide (`SETUP.md`) | Complete | Windows 10/11 and Linux: firmware, driver or udev rule, link check, later firmwares, calibration |
| Servo calibration guide | Complete | Joint map as the original firmware has it, the original PID values, the shell procedure (any system) and ServoToolKit (Windows) |
| Link check (`check_robot.py`) | **Verified** without a robot | Its tests run against the robot the SDK emulates, in the CI (Linux) and on Windows 10 with the MSVC and MinGW builds. On Windows 10 it found the camera, loaded the SDK and reported that no robot is on USB |
| Driver on Windows / udev rule on Linux | **Pending hardware** | Our firmware asks Windows for WinUSB itself: its Microsoft OS 2.0 descriptors are checked on a virtual USB bus, Windows has not seen them yet. The original firmware needs Zadig. The udev rule is one step per Linux PC |
| Servo calibration | **Pending hardware** | Needs the robot |
| Display test (`electronbot-cli pattern`) | **Pending hardware** | Runs against the emulated robot in the CI |

**What requires the physical robot:** the driver or rule, putting the firmware in,
calibration, and everything from opening the robot's USB device on: none of
it can run without the device.
