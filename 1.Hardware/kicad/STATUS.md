# Status: KiCad conversion

Converted with KiCad 10.0.0 from the Altium projects in `legacy/1.Hardware/` and checked
board by board. The checks ran on the committed files with `kicad-cli` and KiCad's
`pcbnew` Python module.

## Verified

| Check | BaseConnector | ElectronBot | SensorBoard | ServoDrive | ServoDrive-DK |
|---|---|---|---|---|---|
| Schematic nets (2+ pins) identical to the Altium schematic | 6 / 6 | 55 / 55 | 18 / 18 | 10 / 10 | 14 / 14 |
| Single-pin nets, KiCad = Altium | 2 = 2 | 41 = 41 | 24 = 24 | 13 = 13 | 9 = 9 |
| Board geometry vs. raw import (footprints, pads, tracks, vias, zones, fills, drawings) | 1 change | 1 change | 12 changes | identical | identical |
| Teardrops identical (outline + filled area) | - | 326 | 168 | 44 | 49 |
| DRC unconnected items | 0 | 0 | 0 | 0 | 0 |
| DRC schematic parity | 2 | 4 | 14 | 0 | 4 |
| ERC library / footprint-link issues | 0 | 0 | 0 | 0 | 0 |
| Parts with a 3D model | 4 of 4 | 49 of 49 | 30 of 30 | 10 of 13 (the others are test points) | 12 of 12 |
| Exported in 3D by `tools/export_3d.py` (images, STEP, GLB) | yes | yes | yes | yes | yes |

- **Schematic nets.** The KiCad netlist (`kicad-cli sch export netlist`) was compared
  pin by pin with a netlist extracted straight from the Altium `.SchDoc` files by a
  separate SchDoc reader (not part of this repo). Every Altium net is one KiCad net
  with the same pins, and the other way round.
- **Geometry.** Every board item was compared by UUID between the raw import and the
  final board (teardrops, stored without UUID, by geometry). The only changes are
  the logged micro-repairs: Edge.Cuts lines of 1 to 11 nm removed (BaseConnector 1,
  ElectronBot 1, SensorBoard 6) and 6 SensorBoard arc ends snapped by at most 10 nm.
  Net names change but the partition of items into nets is the same.
- **Parity.** What remains are the pads that have no pin in the symbol (see the
  README): BaseConnector `CON1.0` x2; ElectronBot `CON1.0` x2, `P1.SH1/SH2`;
  SensorBoard `CON1.0` x2, `CON2.0` x2, `P1..P5.SH1/SH2`; ServoDrive-DK
  `P1/P2.SH1/SH2`.

## DRC and ERC findings that come from the original design

Counts with the Altium design rules applied. Before post-processing, the same boards
had 163 / 1416 / 1113 / 382 / 506 DRC violations and 22 / 215 / 129 / 58 / 59
parity errors (BaseConnector / ElectronBot / SensorBoard / ServoDrive / ServoDrive-DK).

| DRC type | BaseConnector | ElectronBot | SensorBoard | ServoDrive | ServoDrive-DK | Cause |
|---|---|---|---|---|---|---|
| silk_* / text_height | 4 | 18 | 4 | 14 | 18 | Silkscreen overlaps and small text, unchecked in Altium |
| zones_intersect | - | 51 | 19 | 3 | 3 | Altium teardrops of the same net overlapping |
| solder_mask_bridge | - | 51 | - | - | - | 3 mil mask openings of fine-pitch QFN/LQFP pads touching neighbours or the pour |
| via_dangling | 3 | 1 | 1 | - | - | Vias connected on one layer only |
| track_dangling / tracks_crossing | - | - | 15 / 2 | - | - | Zero-length track pieces (copper dots) in the Altium file. The crossing test flags two /USB_DP_ST dots that are 0.33 mm or more from the /USB_DM_ST track: a false positive on zero-length segments |
| annular_width / padstack | 2 / 2 | - / 1 | - | - | - | USB-C shell holes (USB1 pad `0`) drawn as plated holes with a 2.8 um ring (BaseConnector); exposed pad whose paste reduction is larger than the pad, so it gets no paste (ElectronBot U4 pad 33) |
| lib_footprint_mismatch | - | 5 | - | - | - | The five RES_0402 placed at 180 degrees: same shapes, line directions reversed and a 10 nm asymmetry in the Altium data |

ERC findings (all boards): pins left open without no-connect flags (the Altium
schematics do not mark them), power inputs fed only through passive pins (KiCad
wants a `PWR_FLAG`), wire ends off KiCad's 50 mil grid (310 on ElectronBot), wire
ends that touch nothing, and net labels on a single pin. None of them is a
connection difference; the netlist check above is the authority.

## Not verified

- **Gerbers.** Gerbers plotted from these projects have not been compared with the
  original `legacy/1.Hardware/<Board>/Gerber/`. Use the original Gerbers to fabricate.
- **Zone refill.** The copper pours are Altium's fills. Refilling them in KiCad with
  the ported rules was not tried and may differ slightly from the Altium pours.
- **GUI review.** The projects were loaded by `kicad-cli` (ERC, DRC, netlist, PDF
  plots) and `pcbnew`; the schematic plots of ServoDrive, SensorBoard and ElectronBot
  were checked by eye. The 3D view and editing in the KiCad GUI were not checked.
- **Other KiCad versions.** Files are in KiCad 10 format; older KiCad versions cannot
  open them.
