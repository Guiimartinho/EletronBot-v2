# KiCad projects (converted from Altium)

KiCad 10 versions of the five Altium projects in [`legacy/1.Hardware/`](../../legacy/1.Hardware/):
schematic, PCB and project-local symbol and footprint libraries (3D models
embedded). The Altium projects stay the reference and are not modified; these
copies make the boards viewable and editable with free tools.

| Board | Folder | What it is | Size |
|---|---|---|---|
| ElectronBot | [`electronbot/`](electronbot/) | Head board: STM32F405, USB3300 HS PHY, CP2102 UART bridge, round 240x240 LCD, microSD, LP2992 LDO | 37.6 x 39.4 mm, 49 parts |
| SensorBoard | [`sensorboard/`](sensorboard/) | Body board: HS8836A USB hub, MPU6050 IMU, PAJ7620U2 gesture sensor, five SH1.0 I2C/power ports | 34.1 x 24.1 mm, 30 parts |
| ServoDrive | [`servodrive/`](servodrive/) | Joint controller inside each servo: STM32F030/F042 (TSSOP-20), FM116B H-bridge, TL431 reference | 7.7 x 9.1 mm, 13 parts |
| ServoDrive-DK | [`servodrive-dk/`](servodrive-dk/) | ServoDrive development variant: SH1.0 connectors for I2C + 5 V (P2) and UART + SWD (P1) | 14.5 x 16.9 mm, 12 parts |
| BaseConnector | [`baseconnector/`](baseconnector/) | Base adapter: USB Type-C to the 8-pin FFC | 22.3 x 14.3 mm, 4 parts |

All boards are two copper layers.

## In 3D

The boards, routed and with every part mounted:

| Board | Top | Bottom |
|---|---|---|
| ElectronBot | <img src="renders/ElectronBot-3d-top.webp" width="360" alt="ElectronBot from the top"> | <img src="renders/ElectronBot-3d-bottom.webp" width="360" alt="ElectronBot from the bottom"> |
| SensorBoard | <img src="renders/SensorBoard-3d-top.webp" width="360" alt="SensorBoard from the top"> | <img src="renders/SensorBoard-3d-bottom.webp" width="360" alt="SensorBoard from the bottom"> |
| ServoDrive | <img src="renders/ServoDrive-3d-top.webp" width="360" alt="ServoDrive from the top"> | <img src="renders/ServoDrive-3d-bottom.webp" width="360" alt="ServoDrive from the bottom"> |
| ServoDrive-DK | <img src="renders/ServoDrive-DK-3d-top.webp" width="360" alt="ServoDrive-DK from the top"> | <img src="renders/ServoDrive-DK-3d-bottom.webp" width="360" alt="ServoDrive-DK from the bottom"> |
| BaseConnector | <img src="renders/BaseConnector-3d-top.webp" width="360" alt="BaseConnector from the top"> | <img src="renders/BaseConnector-3d-bottom.webp" width="360" alt="BaseConnector from the bottom"> |

[`renders/`](renders/) also has the straight views of each face.

[`tools/export_3d.py`](tools/export_3d.py) makes these images, and each board as
STEP (for a CAD program) and GLB (for Windows 3D Viewer or a browser), with its
parts, tracks, pads, zones, solder mask and silkscreen. The STEP and GLB files go
to `3d/`, which Git ignores: they add up to about 90 MB.

```bash
pip install pillow
python 1.Hardware/kicad/tools/export_3d.py                              # all, 5 minutes
python 1.Hardware/kicad/tools/export_3d.py --only 3d ElectronBot
```

It needs KiCad 10 only: the parts' 3D models are inside the board files. It is
written for Windows, Linux and macOS (run on Windows 10 so far). It finds `kicad-cli` in `PATH` or in the usual install
folder; for any other place, set `KICAD_CLI` or give `--kicad-cli`.

## Opening a project

Open `<folder>/<Board>.kicad_pro` in **KiCad 10.0 or newer**. Nothing has to be
installed: each project carries its own library (`<Board>.kicad_sym`,
`<Board>.pretty/`) and its `sym-lib-table` / `fp-lib-table` point at it through
`${KIPRJMOD}`.

Each project is self-consistent: every footprint is linked to its symbol, the board
nets carry the schematic net names, and the design rules are the Altium ones.
Verification results are in [STATUS.md](STATUS.md).

## How they were made

KiCad imports Altium schematics only from its GUI (`kicad-cli` imports PCBs only),
and the raw import is not consistent. Three scripts in [`tools/`](tools/) turn the
Altium projects into these folders:

| Script | Runs with | What it does |
|---|---|---|
| [`convert_all.ps1`](tools/convert_all.ps1) | PowerShell | Copies each Altium project to a work folder, imports it, post-processes it into `1.Hardware/kicad/<folder>` |
| [`import_altium.ps1`](tools/import_altium.ps1) | PowerShell | Drives *File > Import Non-KiCad Project > Altium Project* through Win32 messages (open dialog, destination, layer auto-match, save) |
| [`postprocess_import.py`](tools/postprocess_import.py) | KiCad's `python.exe` | Fixes the import (below); needs `pcbnew` and `wx`, which ship with KiCad |

Regenerate everything (Windows, KiCad 10, about 2 minutes; KiCad windows open and
close on their own, do not click them):

```powershell
.\1.Hardware\kicad\tools\convert_all.ps1 -KiCadBin 'C:\Program Files\KiCad\10.0\bin' -Force
```

Every import gets fresh UUIDs, so a regenerated project differs textually from the
committed one even when nothing changed.

### What the post-processing fixes

| Problem in the raw import | Fix |
|---|---|
| Root sheet UUID differs from the symbol instance paths, so KiCad loses the wire-only (unnamed) nets: 28 of the 103 multi-pin nets of the five boards | Root UUID realigned |
| Symbols named `MyPcbLib:root_0_电阻-0402_MyPcbLib.IntLib`, several copies of the same part (plus a `mirrored_` copy for a mirrored one), no library table | One project library per board, clean names, identical copies merged (ServoDrive 13 to 11, SensorBoard 16 to 11, ElectronBot 23 to 18) |
| Power symbols unannotated (`#PWR?`) | Numbered `#PWR01`... |
| Symbol `Footprint` fields without a library nickname; footprints not linked to symbols | Fields point at the project footprint library; each footprint gets its symbol path, sheet file and the symbol fields, as *Update PCB from Schematic* would |
| Board nets keep Altium names (`SWCLK_1`, `NetC3_1`) | Renamed to the schematic names (`/SWCLK`, `Net-(U1-BYPASS)`); unconnected pins get their `unconnected-(...)` nets |
| Altium free pads (wire solder pads, e.g. the ServoDrive motor, potentiometer and bus pads) imported as reference-less footprints | Marked board-only, excluded from BOM and position files |
| KiCad default design rules (0.2 mm clearance and track, 0.6 / 0.3 mm via), 0.5 mm zone clearance | Altium rules applied, see below |
| Custom-size sheets put KiCad's title block on top of the drawing | ServoDrive, ServoDrive-DK and BaseConnector moved to A4, SensorBoard to A3; nothing on the sheets moves |
| The only sheet is numbered 2 (title block "Id: 2/1") | Numbered 1 |
| Edge.Cuts lines of 1 to 11 nm and arcs whose ends miss by up to 10 nm | Removed / snapped (logged; the only geometry edits, all below 1 um) |

### Design rules

The five PcbDocs use the same Altium rule set, applied to every project:

| Rule | Altium | KiCad |
|---|---|---|
| Clearance (also zones and teardrops) | 4 mil | 0.1016 mm |
| Track width, minimum and default | 4 mil | 0.1016 mm |
| Via (default) | 16 / 8 mil | 0.4064 / 0.2032 mm |
| Via diameter, minimum | 12 mil | 0.3048 mm |
| Via annular ring, minimum | (12 - 6) / 2 mil, implied by the via rule | 0.0762 mm |
| Hole size, minimum | 8 mil | 0.2032 mm |
| Hole to hole | 10 mil | 0.254 mm |
| Hole to copper | part of Clearance | 0.1016 mm |
| Solder mask expansion | 3 mil | 0.0762 mm (imported) |
| Copper to board edge | no rule | 0 (pours stop at their own outline, as in Altium) |

Not ported: the 10 mil preferred width of the power and ground nets (Altium rules
`VCC` and `GND`) and the `Logo` net class rules (8 mil clearance). KiCad applies the
defaults above to every net, so route new power tracks wider by hand.

## Things to know before editing

- **Pads that have no pin in the symbol.** The connector shields (`SH1`/`SH2` on the
  SH1.0 connectors) and the FFC mounting pads (`0`) are tied to GND on the boards
  but have no pin in their symbols, as in the Altium projects. DRC's schematic
  parity reports them (0 to 14 per board, listed in STATUS.md). *Update PCB from
  Schematic* would disconnect them: add the pins to the symbol and wire them to GND
  first.
- **`ALTIUM_VALUE` field.** Altium's `Value` parameter, kept as a field. It is
  often a leftover library default (ServoDrive C1 `0.1u`, R1 and R2 `22R`). KiCad's
  `Value` comes from the Altium *Comment* (C1 `10uF`, R1 `120R`, R2 `10K`), which is
  also what the boards show.
- **ServoDrive MCU.** The symbol is `STM32F030F4P6`; its value reads
  `STM32F030F6/STM32F042F6` (pin-compatible TSSOP-20). The firmware in
  `legacy/2.Firmware/ServoDrive-fw` targets the STM32F042.
- **Names.** Library item names were translated: 电容-0402 → `Capacitor-0402`,
  电阻-0402 → `Resistor-0402`, 测试点 → `TestPoint`, 晶振-3Pin → `Crystal-3Pin`,
  晶振-3P → `Crystal-3P`. Field values and descriptions stay as drawn, some in
  Chinese: 测试点 (test point), 村田贴片 (Murata SMD), 显示屏 (display),
  六轴传感器 (6-axis sensor).
- **For fabrication**, the original Gerbers in `legacy/1.Hardware/<Board>/Gerber/` remain
  the known-good files; Gerbers plotted from these projects have not been compared
  with them.
