# 3D-print kit

The printed parts of the ElectronBot body, taken from the author's CAD model and
ready to send to a printing service: 17 binary STL files in millimetres, 23 pieces
for one robot, 117 cm³ of material.

## Parts to print (one robot)

| File | Qty | Where | Size (mm) | Volume (cm³) |
|---|---|---|---|---|
| [`head-front-shell.stl`](print-kit/head-front-shell.stl) | 1 | head, face side | 46.5 x 48.2 x 48.0 | 9.20 |
| [`head-rear-shell.stl`](print-kit/head-rear-shell.stl) | 1 | head, back | 48.2 x 44.1 x 38.7 | 14.32 |
| [`neck.stl`](print-kit/neck.stl) | 1 | neck | 19.0 x 23.0 x 30.0 | 2.43 |
| [`control-board-holder.stl`](print-kit/control-board-holder.stl) | 1 | front of the neck, holds the control board | 8.0 x 6.1 x 8.4 | 0.14 |
| [`body-front-shell.stl`](print-kit/body-front-shell.stl) | 1 | body, front | 53.9 x 52.8 x 48.5 | 16.54 |
| [`body-rear-shell-left.stl`](print-kit/body-rear-shell-left.stl) | 1 | body, back left | 28.0 x 50.9 x 45.5 | 18.74 |
| [`body-rear-shell-right.stl`](print-kit/body-rear-shell-right.stl) | 1 | body, back right | 28.0 x 50.9 x 45.5 | 18.65 |
| [`base-top-cover.stl`](print-kit/base-top-cover.stl) | 1 | base, top | 60.0 x 59.5 x 14.2 | 21.43 |
| [`base-bottom-cover.stl`](print-kit/base-bottom-cover.stl) | 1 | base, bottom | 59.7 x 59.4 x 13.5 | 8.19 |
| [`arm-push-rod-left.stl`](print-kit/arm-push-rod-left.stl) | 1 | inside the body, left arm roll | 13.3 x 18.1 x 8.5 | 0.34 |
| [`arm-push-rod-right.stl`](print-kit/arm-push-rod-right.stl) | 1 | inside the body, right arm roll | 13.3 x 18.1 x 8.5 | 0.34 |
| [`arm-inner-shell.stl`](print-kit/arm-inner-shell.stl) | 2 | arm, body side | 11.0 x 16.3 x 35.6 | 1.02 |
| [`arm-outer-shell.stl`](print-kit/arm-outer-shell.stl) | 2 | arm, outside | 10.3 x 16.3 x 35.1 | 1.28 |
| [`shoulder-shaft.stl`](print-kit/shoulder-shaft.stl) | 2 | shoulder | 9.0 x 8.1 x 10.0 | 0.20 |
| [`arm-push-rod-shaft.stl`](print-kit/arm-push-rod-shaft.stl) | 2 | arm, end of the push rod | 4.3 x 8.0 x 3.9 | 0.05 |
| [`gear-16t.stl`](print-kit/gear-16t.stl) | 2 | shoulder pitch, on the servo horn | 7.7 x 18.0 x 18.0 | 0.46 |
| [`gear-12t.stl`](print-kit/gear-12t.stl) | 2 | shoulder pitch, on the shoulder shaft | 7.8 x 14.0 x 14.3 | 0.38 |

Left and right are the robot's own. The CAD assembly has only the left arm; its
parts are symmetric front to back within 0.2 mm, so the same files make the right
arm and the quantities above count both arms (see [STATUS.md](STATUS.md)).

[`push-rod-stop.stl`](print-kit/push-rod-stop.stl) is the small stop on each
push-rod screw. The author cuts it from rubber cord instead of printing it; the
file only shows its size (3.5 x 4.0 x 4.2 mm).

[`print-kit/manifest.csv`](print-kit/manifest.csv) has the same list with the
original part names, triangle counts and the offset each part was moved by.

## Other parts

From the CAD model and the [author's notes](../../docs/upstream/README.en.md):

| Part | Qty | Use |
|---|---|---|
| Ball bearing 6 x 10 x 3 mm (MR106ZZ) | 2 | shoulders |
| Ball bearing 25 x 32 x 4 mm (6705ZZ) | 1 | waist |
| M2 x 25 mm half-thread screw | 2 | arm roll push rods |
| Rubber cord, a few mm long piece | 2 | push-rod stops, glued with cyanoacrylate |
| Micro servo, 4.3 g class | 5 | neck and the four arm joints; board replaced by a ServoDrive |
| Micro servo SG90 (9 g) | 1 | waist; board replaced by a ServoDrive |
| Watch crystal, 31.5 mm diameter | 1 | face glass |
| USB camera module | 1 | soldered to the SensorBoard (the author's model is linked in his notes) |
| Boards | | head board, SensorBoard, BaseConnector and six ServoDrive: [`../hardware/kicad/`](../hardware/kicad/) |
| FFC cable, 8 pins, 0.5 mm pitch | 1 | BaseConnector to SensorBoard (the body turns, so the cable is flexible) |

## Printing

The author's advice:

- **HP Multi Jet Fusion nylon** at a printing service. He suggests JLC's 3D printing
  service and puts the whole set at 200 to 300 CNY.
- FDM may not be accurate enough for the gears.
- LCD resin works, but supports can leave the surfaces uneven and the parts are
  not strong enough.

The files keep the orientation of the assembly, moved to stand on the build plate
(centred on X/Y, lowest point at Z = 0). Pick the print orientation in the slicer,
or leave it to the service. To put a part back where it sits in the assembly,
subtract its offset from `manifest.csv`.

Assembly notes from the author: some servo mounting tabs must be cut short to fit
(fix the servos with hot glue); the small servos lose their back cover when the
board is replaced and are closed with M1 x 10 mm screws; polish and grease the arm
push rods so they slide easily. His notes link an assembly video by another builder.

## Rebuilding the kit

The kit is extracted from `4.CAD-Model/ElectronBot_STLs.zip`, a body-by-body STL
export of the author's Fusion 360 model (968 files, 165 MB, not kept in git). With
that file in place:

```bash
python v2/cad/tools/build_print_kit.py          # standard library only
python -m pytest v2/cad/tests -q                # rebuild must give the same bytes
```

The tool picks the parts the author grouped as fabricated ("加工件") in the model,
stops if one is missing or a new one appears, checks that every mesh is closed, and writes the
triangles unchanged apart from the move to the build plate.
