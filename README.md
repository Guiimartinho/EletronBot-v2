<h1 align="center">ElectronBot v2</h1>

<div align="center">

<i>A downstream continuation of <a href="https://github.com/peng-zhihui/ElectronBot">peng-zhihui/ElectronBot</a> — a WALL-E/EVE-style 6-DOF mini desktop robot with a round LCD face, an onboard camera, and USB control.</i>

</div>

---

## About this fork

This repository keeps the **full original history** of the upstream ElectronBot project and builds new work on top of it. The goal of v2 is to extend the robot with new capabilities (starting with a face-tracking webcam mode) and to modernize the firmware/host software.

> **All new work in this repository — code, documentation, comments, and file names — is written in English.**

The robot is intentionally "thin": all rendering and motion planning happen on a host PC, which streams a 240×240 RGB face image plus 6 joint set-points to the robot over a single USB cable. See the architecture analysis below for the full data/control flow.

## Repository layout

| Path | Contents |
|---|---|
| `legacy/` | **The original project, unmodified**: the folders below and the author's READMEs (`README.md` in Chinese, `enREADME.md` in English) |
| `legacy/1.Hardware/` | Altium PCB projects (head board, ServoDrive, SensorBoard, BaseConnector); KiCad copies in `v2/hardware/kicad/` |
| `legacy/2.Firmware/` | STM32 firmware (ElectronBot-fw on F405, ServoDrive-fw on F042) |
| `legacy/3.Software/` | PC host stack: C++ SDK, Unity Studio, tools (driver, calibration) |
| `legacy/4.CAD-Model/` | STEP models and emoji video assets; print-ready STLs in `v2/cad/` |
| `legacy/5.Docs/` | Datasheets, images, large build dependencies |
| `legacy/6.Tests/` | `TestDisplayUSB` end-to-end bring-up kit |
| `v2/` | **New v2 work (kept separate from the upstream tree)** |
| `docs/` | **v2 documentation (this fork's analysis, roadmap, and plans)** |

## v2 work

New development lives entirely under [`v2/`](v2/), kept separate from the original
project in [`legacy/`](legacy/).

| Phase | Folder | Status |
|---|---|---|
| 0 - Bring-up & diagnostics | [`v2/setup/`](v2/setup/) | guides + connection check |
| 1 - Face-tracking webcam | [`v2/webcam-follow/`](v2/webcam-follow/) | Python app, tests pass |
| 2 - Zephyr head firmware | [`v2/firmware/electronbot-zephyr/`](v2/firmware/electronbot-zephyr/) | code-complete, protocol tests pass |
| 3 - RTOS servo firmware | [`v2/firmware/servodrive-zephyr/`](v2/firmware/servodrive-zephyr/) | reference fw, control tests pass |
| Hardware in KiCad | [`v2/hardware/kicad/`](v2/hardware/kicad/) | 5 Altium boards converted, netlists verified |
| 3D-print kit | [`v2/cad/`](v2/cad/) | 17 STL files, BOM with quantities |

See [`v2/README.md`](v2/README.md) for the full overview and what is verified vs.
pending hardware.

## v2 documentation

| Document | Description |
|---|---|
| [Architecture analysis](docs/architecture-analysis.md) | In-depth analysis of the whole project (hardware, firmware, host, protocol) |
| [Roadmap](docs/roadmap.md) | v2 roadmap: webcam-follow, possible Zephyr port, phased plan + risks |
| [Phase 1 — Face-tracking webcam](docs/phase-1-webcam-follow.md) | Implementation plan for the face-tracking virtual webcam |
| [Recommendations for upstream](docs/recommendations-upstream.md) | Constructive feedback for the original maintainers |

PDF renders of the analysis, roadmap, and phase-1 plan live alongside their Markdown sources in `docs/`.

## Credits & license

Original project and hardware/firmware/software design by **[peng-zhihui](https://github.com/peng-zhihui)**. The original project, with the author's READMEs, is preserved in [`legacy/`](legacy/). This fork is distributed under the same license — see [LICENSE](LICENSE).
