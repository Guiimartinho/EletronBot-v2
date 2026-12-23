<h1 align="center">ElectronBot v2</h1>

<div align="center">

**English** · [Português (Brasil)](README.pt-BR.md)

<i>The mini desktop robot created by <a href="https://github.com/peng-zhihui">peng-zhihui (稚晖君)</a>, continued: software for Windows and Linux, firmware on Zephyr, boards in KiCad, and tests for all of it.</i>

<br>

<img src="4.CAD-Model/animation/electronbot.gif" width="480" alt="The robot comes apart, is assembled part by part with its boards, then moves its six joints">

<i>The assembly and the six joints, from the original CAD model and this version's KiCad boards (<a href="4.CAD-Model/README.md#animation">how it is made</a>, <a href="4.CAD-Model/animation/electronbot.mp4">video</a>)</i>

</div>

---

## The original project

**ElectronBot was created by [peng-zhihui (稚晖君)](https://github.com/peng-zhihui)**: the idea, the mechanics, the electronics, the firmware and the software. All of it was shared as open source, and this repository exists thanks to that:

> **[github.com/peng-zhihui/ElectronBot](https://github.com/peng-zhihui/ElectronBot)** · video on [YouTube](https://www.youtube.com/watch?v=F29vrvUwqS4) and [bilibili](https://www.bilibili.com/video/BV1ka411b76m/) · GPL-3.0

This repository continues that work. It keeps the original's whole Git history, and the original files are in [`legacy/`](legacy/), unedited, with the original README in [Chinese](legacy/README.md) and [English](legacy/enREADME.md). If you like the robot, give the original a star.

These people contributed to the original, and their work is in it too:

| Who | What |
|---|---|
| [gyxkgz](https://github.com/gyxkgz) (Guo Yaoxin) | The smaller servo firmware, on the STM32 LL library, and its fixes |
| [dbgba](https://github.com/dbgba) | The AutoHotkey pack, with its demos |
| [jinsonli](https://github.com/jinsonli) | The servo tuning tool (ServoToolKit), and the [voice version](https://github.com/jinsonli/ElectronBot-Voice) |
| [imliubo](https://github.com/imliubo) | Electron Studio for Linux |
| [eagleanurag](https://github.com/eagleanurag) (Anurag Pandey) | The English README |
| [leazer](https://github.com/leazer) | The table of the servos' I2C commands |
| [oooooohmygosh](https://space.bilibili.com/38053181) | The emoji animations |
| [数码甲鱼的简单生活](https://space.bilibili.com/1668139036) and [绿荫阿广](https://space.bilibili.com/25228512) | The assembly tutorials on video |

## What this version adds

| | Original ElectronBot | This version (v2) |
|---|---|---|
| **Computer** | The SDK drives the robot from Windows | Windows 10/11 and Linux |
| **Driver on Windows** | Installed by hand, with Windows' driver signature check turned off | Windows installs it by itself, with this version's firmware |
| **PC library (SDK)** | C++ DLLs that need OpenCV and the libusb-win32 driver | One small C library on libusb-1.0, with a Python binding and a command-line tool. It keeps the original's `AHK_*` calls, and can emulate the robot |
| **Webcam** | A demo that puts your face on the robot's display and waves | An app that turns the robot to follow you, shows live eyes, and gives a virtual camera for video calls |
| **Head firmware** | STM32 HAL and FreeRTOS | Zephyr, with the same USB protocol. A servo that stops answering no longer stops the display and the USB |
| **Updating the firmware** | With a programmer (ST-Link) wired to the board | [Through the USB cable](2.Firmware/electronbot-zephyr/README.md#a-new-firmware-over-usb), from the Studio or the command line. If the new one does not work, the robot goes back to the one it had. The programmer is needed only the first time |
| **Imitating you** | A demo for AutoHotkey, with a separate gesture program: four gestures | [The robot does as you do](3.Software/mimic/), from an ordinary camera: arms, body, head, and the expression of your face |
| **Voice** | A demo for AutoHotkey, with Windows' speech recognition | [An assistant](3.Software/voice-assistant/) in Portuguese and English that listens and speaks on the computer itself, with or without a language model |
| **The computer** | Demos for AutoHotkey: WeChat messages, showing an expression when the robot is plugged in | [It reacts to it](3.Software/pc-events/): dances to the music, tells of notifications and meetings, sleeps while you are away, celebrates when a command ends well |
| **The house and the phone** | A demo for AutoHotkey that presses a smart-home switch, with a relay on a serial port | The robot in [Home Assistant](3.Software/home-assistant/), for its automations; and a QR code that opens the Studio [on the phone](3.Software/studio/README.md#from-the-phone) |
| **Its senses** | The board in its chest has a gesture sensor and a motion sensor, which the firmware does not use | [It notices](2.Firmware/electronbot-zephyr/README.md#what-it-notices) a hand that passes or waves, and somebody who lifts it, shakes it or puts it down. It looks at the hand, waves back, and gets dizzy |
| **Without a computer** | The display waits for a program on the PC. The slot for a microSD card is not used | [A face of its own](2.Firmware/electronbot-zephyr/README.md#on-its-own), which blinks, looks at your hand and falls asleep; and your pictures, GIFs and videos, which the Studio sends over USB to the card |
| **Protecting the robot** | The joints jump to wherever the PC says, and hold it for ever | The [firmware](2.Firmware/electronbot-zephyr/README.md#protecting-the-robot) limits their speed, opens a raised arm so that it clears the head, stops pushing when something blocks a joint, and rests when the program on the PC is gone |
| **Servo firmware** | For the STM32F042, in HAL and LL versions | The original stays; a Zephyr version is a reference for a larger chip |
| **Boards** | Altium Designer, and Gerber files | Also in KiCad 10, which is free: the same connections and routing, [3D images](1.Hardware/kicad/README.md#in-3d), STEP and GLB |
| **Mechanics** | The CAD model (STEP and Fusion 360) | Also 17 parts ready to print, with the list of what to buy, and the animation above |
| **Animation studio** | Electron Studio, on Unity | [ElectronBot Studio](3.Software/studio/), in the browser: the robot in 3D, 18 expressions, moves to play, make and record, and an API for other programs. It runs on your computer, or [on a server](3.Software/studio/README.md#on-a-server) for every browser at home |
| **Tests** | A display test, run by hand on the robot | 530 Python tests, 121 firmware tests on emulated hardware and 24 tests of the PC library, run in one Docker container that publishes a report |
| **Guides** | README in Chinese and English | Setup and calibration on Windows and Linux, architecture, USB protocol, and the status of each part |

> **This version has not run on a real robot yet.** Everything in its column was checked with tests and emulation. The `STATUS.md` file of each folder says what still waits for the hardware.

## Try it

**Without the robot**, on Windows or Linux. The [Studio](3.Software/studio/): an emulated robot in 3D, in your browser, to move and to animate.

![ElectronBot Studio: taking the robot by an arm, changing its face, playing a move and seeing the mechanism inside](3.Software/studio/studio.webp)

```bash
cd 3.Software/studio
pip install -r requirements.txt
python studio.py
```

The webcam app, which follows a person in an emulated room:

```bash
cd 3.Software/webcam-follow
pip install -r requirements.txt
python models/fetch.py                          # the face detector's model (230 KB)
python main.py --sim --preview --no-vcam
```

**With the robot:** [`6.Tests/bring-up/SETUP.md`](6.Tests/bring-up/SETUP.md) goes from the firmware to the calibrated servos, on Windows 10/11 or Linux.

## What is where

[`legacy/`](legacy/) is the original project, and nothing in it is edited. Everything else is this version's work, in the same numbered folders. The one exception is [`LICENSE`](LICENSE), the original's, which covers the whole repository.

| Folder | What it is | Checked so far |
|---|---|---|
| [`1.Hardware/kicad/`](1.Hardware/kicad/) | The five boards converted from Altium to KiCad 10, with the conversion tools, and [in 3D](1.Hardware/kicad/README.md#in-3d) | Netlists match the Altium schematics 1:1; no unrouted net; every part has its 3D model |
| [`1.Hardware/servodrive-v2/`](1.Hardware/servodrive-v2/) | Study of a joint board with a chip large enough for an RTOS | n/a |
| [`2.Firmware/electronbot-zephyr/`](2.Firmware/electronbot-zephyr/) | The head firmware (STM32F405) on Zephyr. Programs for the original robot keep working | Builds; 110 tests against an emulated display, servos, sensors, microSD card, flash and USB host; boots on Renode, with a card and without one, and changes its firmware there |
| [`2.Firmware/servodrive-zephyr/`](2.Firmware/servodrive-zephyr/) | A servo firmware on Zephyr, for the `nucleo_g431rb` (the board's STM32F042 is too small for Zephyr) | Builds; 11 tests in a closed loop on emulated hardware |
| [`3.Software/electronbot-sdk/`](3.Software/electronbot-sdk/) | The PC library: C on libusb-1.0, a Python binding, a command-line tool, and an emulated robot | Builds with Visual Studio, MinGW-w64 and GCC, and passes its tests, on Windows 10 and Linux |
| [`3.Software/home-assistant/`](3.Software/home-assistant/) | The robot in Home Assistant, by MQTT: messages, expressions, moves, joints, and its display | 50 tests, with Mosquitto; a real Home Assistant 2026.4 |
| [`3.Software/pc-events/`](3.Software/pc-events/) | Reacting to the computer: music, notifications, meetings, commands | 32 tests, with songs whose beat is known, on Windows 10 and Linux |
| [`3.Software/studio/`](3.Software/studio/) | The Studio: the robot in 3D in the browser, its expressions and moves, and an API for other programs | 127 tests, with the emulated robot, on Windows 10 and Linux; the page used in Chrome, also from a server |
| [`3.Software/mimic/`](3.Software/mimic/) | The robot imitates you: your pose and your face, from a camera | 16 tests, against a drawn person whose angles are known, on Windows 10 and Linux |
| [`3.Software/voice-assistant/`](3.Software/voice-assistant/) | Talk with the robot | 54 tests; a synthetic voice's commands understood 97 times out of 100, on Windows 10 |
| [`3.Software/webcam-follow/`](3.Software/webcam-follow/) | The webcam that follows your face, with an emulator of the robot | 114 tests and a full run against the emulator, on Windows 10 and Linux |
| [`4.CAD-Model/`](4.CAD-Model/) | The [animation](4.CAD-Model/README.md#animation), and the kit of printed parts (STL, named in English) | The movements match the firmware's ranges and the CAD model; every part of the kit is closed and printable |
| [`5.Docs/`](5.Docs/) | Analysis of the original, roadmap and plans | n/a |
| [`6.Tests/bring-up/`](6.Tests/bring-up/) | Setting the robot up, and `check_robot.py`, which checks the link | The check passes against the emulated robot on Windows 10 and Linux |
| [`6.Tests/ci/`](6.Tests/ci/) | The builds, tests, coverage and emulation of all of the above, in one Docker container that publishes an HTML report | Every stage passes |

## Tests

Everything that can be checked without the robot runs in [`6.Tests/ci/`](6.Tests/ci/README.md): one Docker container with Zephyr 4.5.1, its SDK and Renode.

| Stage | What runs | Last result |
|---|---|---|
| `sdk` | The PC library, built for Linux and tested, then built for Windows x64 | 24 tests pass; 98% line coverage |
| `python` | `pytest` over `2.Firmware`, `3.Software`, `4.CAD-Model` and `6.Tests/bring-up` | 526 tests pass and 4 are skipped; 94% line coverage |
| `webcam` | The webcam app driving its emulated robot through a 14 s visit | The face is found in all 345 frames in which the person is in view, and never while they are away |
| `zephyr` | The firmware against an emulated display, servos, sensors, microSD card, flash and USB host (Twister, `native_sim`) | 121 tests pass; 96% line coverage of the firmware sources |
| `builds` | The firmware for the real boards, and the head's update file | Head: 175 KB of flash, and 27 KB for its bootloader; servo: 55 KB |
| `renode` | The head firmware and its bootloader on an emulated STM32F405: with a microSD card, without one, and changing the firmware | 15 tests pass |

The Python tests also run without the container, from the repository root:

```bash
python -m pytest 2.Firmware 3.Software 4.CAD-Model 6.Tests/bring-up -q
```

A few are skipped there when what they need is missing: the CAD export, the YuNet model, OpenCV's contrib trackers, or the PC library (the webcam tests build it when CMake and a C compiler are there).

Still waiting for the hardware: putting the firmware in, updating it by the cable, the first USB connection (Windows installing the driver by itself), and anything that touches the real USB, SPI, I2C, flash or servos. On the robot, the acceptance tests are `electronbot-cli`, the webcam app, and the original `Sample.exe`.

## Documentation

| Document | What it has |
|---|---|
| [Architecture analysis](5.Docs/architecture-analysis.md) | The whole original project: hardware, firmware, PC software and protocol |
| [Roadmap](5.Docs/roadmap.md) | The phased plan and its risks, and where each phase stands |
| [Webcam plan](5.Docs/phase-1-webcam-follow.md) | How the face-tracking webcam was planned |
| [Recommendations for upstream](5.Docs/recommendations-upstream.md) | Constructive feedback for the original project |
| [Merging upstream](5.Docs/merging-upstream.md) | How to bring new work from the original into this repository |

The PDFs next to the first three were made before the original moved into `legacy/` and before later corrections: the Markdown is current.

New work in this repository (code, documentation, comments and file names) is in English. This page also has a [version in Portuguese](README.pt-BR.md).

## License

GPL-3.0, the original's license: see [LICENSE](LICENSE). The original ElectronBot is copyright of peng-zhihui and the people who contributed to it; what this version adds is shared under the same terms.
