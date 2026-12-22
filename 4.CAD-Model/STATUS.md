# Status: CAD model

## Print kit: verified

- **Complete.** The export holds 18 parts grouped as fabricated ("加工件"); all 18
  are in the kit, and `build_print_kit.py` stops if one goes missing or a new one
  appears.
- **Unchanged geometry.** Every file has exactly the triangles of the exported
  body, in the same order, only moved to the build plate. The move is in
  `manifest.csv`.
- **Printable meshes.** Every mesh is closed and consistently oriented: each edge
  is shared by exactly two triangles in opposite directions. The volume is positive
  (normals point outwards). This was checked after conversion to binary
  (single-precision) STL.
- **Readable files.** The binary files were also read with an independent reader
  (numpy): the header counts match the file sizes, the stored normals follow the
  vertex order, and the parts are centred and stand at Z = 0.
- **Reproducible.** `4.CAD-Model/tests/test_print_kit.py` (28 tests) checks every file
  against the manifest. When the export is present, it also rebuilds the kit and
  compares it byte for byte.

### One arm in the model, two on the robot

The CAD assembly contains only the robot's left arm: the arm shells, shoulder
shaft, push-rod shaft, gears, bearing and both arm servos all sit at +X. The
right arm needs the mirror image of these parts. A part can be printed from the
same file when it is congruent to its mirror image, which is true when it has a
plane of symmetry.

Each part was reflected through its candidate planes, and the reflected surface
was compared with the original. The table gives the largest distance for the
best plane found:

| Part | Plane of symmetry | Largest deviation |
|---|---|---|
| arm inner shell | front to back | 0.20 mm |
| arm outer shell | front to back | 0.21 mm |
| shoulder shaft | front to back | 0.14 mm |
| arm push-rod shaft | front to back | 0.15 mm |
| gear 12T | through the gear axis | 0.09 mm |
| gear 16T | through the gear axis | 0.26 mm (99 % of the surface within 0.06 mm) |
| push-rod stop | front to back | 0.03 mm |

These deviations are local (median distance 0.01 to 0.03 mm) and of the size of
the STL tessellation. They are below what MJF nylon holds (about ±0.3 mm), so the
same files serve both arms, and the quantities count two.

The pairs that do have separate files:

- The two arm push rods are mirror images of each other within 0.4 mm.
- The two rear body shells are not: besides the mirroring they differ by up to
  1.5 mm near the top edge. Both files are needed.

## Not verified

- **Nothing has been printed.** Fit, tolerances and the gear mesh are the author's
  design; they have not been tested on parts made from these files.
- **The right arm** is not in the CAD model. Using the left-arm parts for it rests
  on the symmetry check above.
- **Other parts list.** It comes from the CAD model and the author's notes, not
  from a build. The model has no fasteners besides the push-rod screw, so small
  screws for the shells are not listed.
- **Print orientation** is the assembly orientation, not chosen for printing.

## Animation: verified

Checked by `4.CAD-Model/tests/test_animation.py`, in the CI:

- **The joints** stay in the ranges of the firmware's table and go from end to end of
  each.
- **The axes.** In the CAD model, the shoulder's bearing, 12-tooth gear, push-rod screw and stop
  are centred on the shoulder axis taken from the author's Electron Studio, within
  0.05 mm.
- **The mechanism.** 30° of roll push the rod by 2.0 mm, which takes 11° of the roll servo; the
  firmware gives that servo 12°. The gears turn opposite ways, by 12 to 16 teeth.
- **The boards.** The KiCad boards put the microSD socket, the STM32, the USB-C and the
  FFC connector where the CAD assembly has them, within 0.2 mm.
- **The raised arms** clear the head with 15° of roll or more, for any pitch of the head.

Clearance between the arm's shells and the head's, in mm, with the head level (negative: the
arm is in the head). Nodding by 15° changes it by up to 1 mm.

| Pitch | Roll 0° | 5° | 10° | 15° | 20° | 25° | 30° |
|---|---|---|---|---|---|---|---|
| 120° | 5.5 | 6.5 | 7.6 | 8.7 | 9.7 | 10.7 | 11.5 |
| 130° | 2.4 | 3.9 | 5.4 | 6.9 | 8.4 | 9.7 | 10.9 |
| 140° | -0.6 | 1.3 | 3.2 | 5.1 | 7.0 | 8.8 | 10.3 |
| 150° | -1.5 | -0.9 | 1.5 | 3.7 | 5.9 | 8.0 | 9.8 |
| 160° | -1.5 | -1.5 | 0.4 | 2.9 | 5.3 | 7.6 | 9.6 |
| 170° | -2.0 | -1.5 | 0.0 | 2.6 | 5.1 | 7.5 | 9.7 |
| 180° | -2.1 | -1.5 | 0.0 | 2.6 | 5.1 | 7.5 | 9.7 |

## Animation: not verified

- It shows the CAD model, not the robot: play in the gears, the cables between body and head, and
  the servos' real ends of travel are not in it.
- `render.py` ran on Windows 10 with an RTX 5080; it is written for Linux too.
