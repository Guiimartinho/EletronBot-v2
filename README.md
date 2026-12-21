<h1 align="center">ElectronBot v2</h1>

<div align="center">

<i>A downstream continuation of <a href="https://github.com/peng-zhihui/ElectronBot">peng-zhihui/ElectronBot</a> — a WALL-E/EVE-style 6-DOF mini desktop robot with a round LCD face, an onboard camera, and USB control.</i>

</div>

---

## About this fork

This repository keeps the **full original history** of the upstream ElectronBot project and builds new work on top of it. The goal of v2 is to extend the robot with new capabilities (starting with a face-tracking webcam mode) and to modernize the firmware/host software.

> **All new work in this repository — code, documentation, comments, and file names — is written in English.**

The robot is intentionally "thin": all rendering and motion planning happen on a host PC, which streams a 240×240 RGB face image plus 6 joint set-points to the robot over a single USB cable. See the architecture analysis below for the full data/control flow.

## Original and new work

- **[`legacy/`](legacy/) is the original project by peng-zhihui**, exactly as upstream has it: the folders `1.Hardware` to `6.Tests` and the author's README in [Chinese](legacy/README.md) and [English](legacy/enREADME.md). Nothing in it is edited here.
- **Everything else is this fork's work**, sorted into the same numbered folders as the original. The one exception is [`LICENSE`](LICENSE), the original license, which covers the whole repository.

## Repository layout

| Folder | What it is | Verified now |
|---|---|---|
| [`1.Hardware/kicad/`](1.Hardware/kicad/) | The five Altium boards of `legacy/1.Hardware` converted to KiCad 10 (schematic, PCB, libraries), with the conversion tools | Netlists match the Altium schematics 1:1 |
| [`1.Hardware/servodrive-v2/`](1.Hardware/servodrive-v2/) | Feasibility study and MCU choice for an RTOS-capable joint board | n/a |
| [`2.Firmware/electronbot-zephyr/`](2.Firmware/electronbot-zephyr/) | Phase 2: the head firmware (STM32F405) ported to Zephyr; the host SDK is unchanged | 3 protocol tests pass; not built yet |
| [`2.Firmware/servodrive-zephyr/`](2.Firmware/servodrive-zephyr/) | Phase 3: reference servo firmware on Zephyr (`nucleo_g431rb`; the board's STM32F042 is too small for Zephyr) | 4 control-law tests pass; not built yet |
| [`3.Software/webcam-follow/`](3.Software/webcam-follow/) | Phase 1: face-tracking virtual webcam (Python, drives the robot through the SDK DLL) | 9 unit tests pass |
| [`4.CAD-Model/`](4.CAD-Model/) | 3D-print kit: the printed parts as binary STL with English names, quantities, and the other parts to buy | 28 tests pass |
| [`5.Docs/`](5.Docs/) | This fork's analysis, roadmap, and plans (see [Documentation](#documentation)) | — |
| [`6.Tests/bring-up/`](6.Tests/bring-up/) | Phase 0: driver, flashing, and servo-calibration guides, plus a read-only connection check | Script syntax OK |

The `STATUS.md` files in these folders say exactly what is verified and what still needs hardware.

## Tests

This environment has **no robot and no embedded toolchain**, so the pure-logic parts run as real tests on the PC: the webcam yaw controller, the USB protocol byte layout and framing, the servo control law, and the print kit. From the repository root:

```bash
python -m pytest 2.Firmware 3.Software 4.CAD-Model -q
```

That is 44 tests; the print-kit rebuild test is skipped when the CAD export is not present (see [`4.CAD-Model/`](4.CAD-Model/)).

Still pending hardware: driver binding, flashing, the Zephyr builds (they need the Zephyr SDK and `west`), and anything that touches the real USB, SPI, I2C, or servos. Those points are marked `TODO` in the code and listed in each `STATUS.md`.

The Zephyr head firmware keeps the **exact host USB protocol** ([`protocol.h`](2.Firmware/electronbot-zephyr/src/protocol.h)), so the unchanged `legacy/6.Tests/TestDisplayUSB/_Released/Windows EXE/Sample.exe` is its acceptance test.

## Documentation

| Document | Description |
|---|---|
| [Architecture analysis](5.Docs/architecture-analysis.md) | In-depth analysis of the whole project (hardware, firmware, host, protocol) |
| [Roadmap](5.Docs/roadmap.md) | v2 roadmap: webcam-follow, possible Zephyr port, phased plan + risks |
| [Phase 1 — Face-tracking webcam](5.Docs/phase-1-webcam-follow.md) | Implementation plan for the face-tracking virtual webcam |
| [Recommendations for upstream](5.Docs/recommendations-upstream.md) | Constructive feedback for the original maintainers |

PDF renders of the analysis, roadmap, and phase-1 plan sit next to their Markdown sources. They were made before the original project moved into `legacy/`, so their paths into it lack that prefix.

## Merging upstream

The `upstream` remote (peng-zhihui/ElectronBot, quiet since February 2025) can still be merged. Git's rename detection applies upstream edits of the original files inside `legacy/`. Files that upstream adds need a look:

- In an existing original folder (for example `1.Hardware/BaseConnector/`), Git reports a "file location" conflict that suggests the path in `legacy/`; `git -c merge.directoryRenames=true merge upstream/main` puts them there directly.
- In a new folder, or directly under a numbered folder, they land among this fork's work. Move them into `legacy/` before committing the merge.

## Credits & license

Original project and hardware/firmware/software design by **[peng-zhihui](https://github.com/peng-zhihui)**, preserved in [`legacy/`](legacy/). This fork is distributed under the same license, GPL-3.0 — see [LICENSE](LICENSE).
