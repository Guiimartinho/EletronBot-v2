<h1 align="center">ElectronBot v2</h1>

<div align="center">

<i>A downstream continuation of <a href="https://github.com/peng-zhihui/ElectronBot">peng-zhihui/ElectronBot</a> — a WALL-E/EVE-style 6-DOF mini desktop robot with a round LCD face, an onboard camera, and USB control.</i>

<br>

<img src="4.CAD-Model/animation/electronbot.gif" width="480" alt="The robot comes apart, is assembled part by part with its boards, then moves its six joints">

<i>The assembly and the movements, from the author's CAD model and this fork's KiCad boards (<a href="4.CAD-Model/README.md#animation">how it is made</a>, <a href="4.CAD-Model/animation/electronbot.mp4">video</a>)</i>

</div>

---

## About this fork

This repository keeps the **full original history** of the upstream ElectronBot project and builds new work on top of it. The goal of v2 is to extend the robot with new capabilities (starting with a face-tracking webcam mode) and to modernize the firmware/host software. The host software runs on **Windows 10/11 and Linux**.

> **All new work in this repository — code, documentation, comments, and file names — is written in English.**

The robot is intentionally "thin": all rendering and motion planning happen on a host PC, which streams a 240×240 RGB face image plus 6 joint set-points to the robot over a single USB cable. See the architecture analysis below for the full data/control flow.

## Original and new work

- **[`legacy/`](legacy/) is the original project by peng-zhihui**, exactly as upstream has it: the folders `1.Hardware` to `6.Tests` and the author's README in [Chinese](legacy/README.md) and [English](legacy/enREADME.md). Nothing in it is edited here.
- **Everything else is this fork's work**, sorted into the same numbered folders as the original. The one exception is [`LICENSE`](LICENSE), the original license, which covers the whole repository.

## Repository layout

| Folder | What it is | Verified now |
|---|---|---|
| [`1.Hardware/kicad/`](1.Hardware/kicad/) | The five Altium boards of `legacy/1.Hardware` converted to KiCad 10 (schematic, PCB, libraries), with the conversion tools, and [in 3D](1.Hardware/kicad/README.md#in-3d) | Netlists match the Altium schematics 1:1; no unrouted net; every part has its 3D model |
| [`1.Hardware/servodrive-v2/`](1.Hardware/servodrive-v2/) | Feasibility study and MCU choice for an RTOS-capable joint board | n/a |
| [`2.Firmware/electronbot-zephyr/`](2.Firmware/electronbot-zephyr/) | Phase 2: the head firmware (STM32F405) ported to Zephyr; programs for the original robot keep working, and Windows installs its driver (WinUSB) by itself | Builds; 15 tests against an emulated LCD, servos and USB host; boots on Renode; not flashed yet |
| [`2.Firmware/servodrive-zephyr/`](2.Firmware/servodrive-zephyr/) | Phase 3: reference servo firmware on Zephyr (`nucleo_g431rb`; the board's STM32F042 is too small for Zephyr) | Builds; 11 tests in a closed loop on emulated hardware; not on a real board yet |
| [`3.Software/electronbot-sdk/`](3.Software/electronbot-sdk/) | The host SDK: a C library on libusb-1.0 and a Python binding that drive the robot from Windows, Linux and macOS, with an emulated robot and the original SDK's `AHK_*` calls | Builds with Visual Studio, MinGW-w64 and GCC, and its tests pass, on Windows 10 and Linux; not run on the robot yet |
| [`3.Software/webcam-follow/`](3.Software/webcam-follow/) | Phase 1: face-tracking virtual webcam (Python, drives the robot through the host SDK), with an emulator of the robot | 114 tests and a closed-loop run against the emulator, on Windows 10 and Linux; not run on the robot yet |
| [`4.CAD-Model/`](4.CAD-Model/) | The [animation](4.CAD-Model/README.md#animation) of the assembly and of the six joints, and the 3D-print kit: the printed parts as binary STL with English names, quantities, and the other parts to buy | The joints' ranges, axes and mechanism in the animation match the firmware and the CAD model; every part of the kit is closed and printable |
| [`5.Docs/`](5.Docs/) | This fork's analysis, roadmap, and plans (see [Documentation](#documentation)) | — |
| [`6.Tests/bring-up/`](6.Tests/bring-up/) | Phase 0: setting the robot up from Windows 10/11 or Linux (firmware, driver or udev rule, servo calibration), and `check_robot.py`, which checks the link | The check passes against the emulated robot on Windows 10 and Linux; the steps on the robot wait for the hardware |
| [`6.Tests/ci/`](6.Tests/ci/) | The CI: builds, tests, coverage and emulation of all of the above, in one Docker container that publishes an HTML report | Every stage passes |

The `STATUS.md` files in these folders say exactly what is verified and what still needs hardware.

## Tests

Everything that can be checked without the robot runs in the CI, [`6.Tests/ci/`](6.Tests/ci/README.md): one Docker container with Zephyr 4.5.1, its SDK and Renode, which publishes an HTML report.

| Stage | What runs | Last result |
|---|---|---|
| `sdk` | The host SDK built for Linux with coverage and tested (`ctest`), then cross-compiled for Windows x64 | 5 test programs pass; 77% line coverage |
| `python` | `pytest` over `2.Firmware`, `3.Software`, `4.CAD-Model` and `6.Tests/bring-up` | 193 tests pass; 96% line coverage |
| `webcam` | The webcam app driving its emulated robot through a 14 s visit | The face is found in all 345 frames in which the person is in view, and never while they are away |
| `zephyr` | Twister on `native_sim`: the firmware against an emulated LCD, servos and USB host | 26 tests pass; 89% line coverage of the firmware sources |
| `builds` | The firmware for the real boards | Head: 114 KB of flash; servo: 55 KB |
| `renode` | The head firmware booted on an emulated STM32F405 | 2 tests pass |

The Python tests also run without the container, from the repository root:

```bash
python -m pytest 2.Firmware 3.Software 4.CAD-Model 6.Tests/bring-up -q
```

A few are skipped there when what they need is missing: the CAD export, the YuNet model, OpenCV's contrib trackers, or the host SDK (the webcam tests build it when CMake and a C compiler are there).

Still pending hardware: flashing, the first USB enumeration (Windows installing WinUSB from our firmware's descriptors), and anything that touches the real USB, SPI, I2C or servos. Each `STATUS.md` lists them.

The Zephyr head firmware keeps the **original's wire protocol** ([`protocol.h`](2.Firmware/electronbot-zephyr/src/protocol.h)). The host SDK speaks it from its own side ([`eb_protocol.h`](3.Software/electronbot-sdk/src/eb_protocol.h)), and the firmware's tests run the SDK's code against the firmware. On the robot, the acceptance tests are `electronbot-cli`, the webcam app, and the original `legacy/6.Tests/TestDisplayUSB/_Released/Windows EXE/Sample.exe` (with the libusb-win32 driver bound by Zadig).

## Documentation

| Document | Description |
|---|---|
| [Architecture analysis](5.Docs/architecture-analysis.md) | In-depth analysis of the whole project (hardware, firmware, host, protocol) |
| [Roadmap](5.Docs/roadmap.md) | v2 roadmap: the phased plan and its risks, and where each phase stands |
| [Phase 1 — Face-tracking webcam](5.Docs/phase-1-webcam-follow.md) | Implementation plan for the face-tracking virtual webcam |
| [Recommendations for upstream](5.Docs/recommendations-upstream.md) | Constructive feedback for the original maintainers |

PDF renders of the analysis, roadmap, and phase-1 plan sit next to their Markdown sources. They were made before the original project moved into `legacy/`, so their paths into it lack that prefix, and before later corrections: the Markdown is current.

## Merging upstream

The `upstream` remote (peng-zhihui/ElectronBot, quiet since February 2025) can still be merged. Git's rename detection applies upstream edits of the original files inside `legacy/`. Files that upstream adds need a look:

- In an existing original folder (for example `1.Hardware/BaseConnector/`), Git reports a "file location" conflict that suggests the path in `legacy/`; `git -c merge.directoryRenames=true merge upstream/main` puts them there directly.
- In a new folder, or directly under a numbered folder, they land among this fork's work. Move them into `legacy/` before committing the merge.

## Credits & license

Original project and hardware/firmware/software design by **[peng-zhihui](https://github.com/peng-zhihui)**, preserved in [`legacy/`](legacy/). This fork is distributed under the same license, GPL-3.0 — see [LICENSE](LICENSE).
