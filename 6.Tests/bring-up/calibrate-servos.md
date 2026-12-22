# Servo Calibration Guide

The six joint boards (ServoDrive) are I2C slaves on a shared bus. Each needs a
unique address and per-servo calibration before the robot can be driven.

## Joint map

The head MCU addresses joints at **even I2C addresses**. The host-facing joint
order (`eb_set_joints`, and `SetJointAngles(j1..j6)` in the original SDK), the
address each joint's board must have, and the range the firmware moves the
joint in (from the original firmware's `Bsp/robot.h`; left and right are the
robot's own):

| Index | Joint | I2C addr | Range (deg) |
|---|---|---|---|
| j1 | Head (neck pitch) | 2 | -15 to 15 |
| j2 | Left arm - roll (opens the arm) | 4 | 0 to 30 |
| j3 | Left arm - pitch (lifts the arm) | 6 | -20 to 180 |
| j4 | Right arm - roll | 8 | 0 to 30 |
| j5 | Right arm - pitch | 10 | -20 to 180 |
| j6 | Body (waist yaw) | 12 | -90 to 90 |

The firmware ignores a set-point outside this range (the joint stays where it
was). The comments of the original AutoHotkey demos swap j3 and j5 ("j3 = right
arm lift"); the firmware's table is the one followed here. The address you give
each board decides which joint it is.

> The webcam-follow app (Phase 1) only uses **j6** (body yaw) and optionally
> **j1** (head). The arm joints are not needed for that feature.

## The original robot's settings

The values the original author gave each servo (the comments in the original
firmware's `Bsp/robot.h`; Kv was left at 0, and every initial angle at 0):

| Joint | Kp | Ki | Kd | Torque limit |
|---|---|---|---|---|
| j1 head | 30 | 0.4 | 200 | 0.5 |
| j2 left arm roll | 50 | 0.8 | 600 | 1 |
| j3 left arm pitch | 50 | 0.8 | 300 | 0.5 |
| j4 right arm roll | 50 | 0.8 | 600 | 1 |
| j5 right arm pitch | 50 | 0.8 | 300 | 0.5 |
| j6 body | 150 | 0.8 | 300 | 0.5 |

## With our firmware: the debug shell (any system)

The Zephyr firmware ([`2.Firmware/electronbot-zephyr`](../../2.Firmware/electronbot-zephyr/README.md))
has a shell on the head board's USART1: TX on PA9, RX on PA10, 115200 baud.
Any 3.3 V USB-serial adapter and terminal will do: PuTTY on Windows,
`picocom -b 115200 /dev/ttyUSB0` on Linux. Joints are numbered as above.

1. **Connect ONE new servo board.** A new board answers as joint 6
   (address 12): `eb servo get 6` shows its angle.
2. **Give it its joint**, unless it is the body: `eb servo config 6 id 3`
   (here, the left arm's pitch). It answers "joint 6 now answers as joint 3".
3. **Set it up**, with the values above (or your own):

   ```text
   eb servo config 3 kp 50
   eb servo config 3 ki 0.8
   eb servo config 3 kd 300
   eb servo config 3 torque 0.5
   eb servo config 3 init 0
   ```

   The servo stores each value in its flash; the shell waits half a second
   after each.
4. **Try it**: `eb servo enable 3 1`, then `eb servo set 3 <angle>` (in the
   servo's own degrees, not the joint's), and `eb servo enable 3 0`.
5. **Repeat** for all six joints, one at a time.

## With the original tools: ServoToolKit (Windows)

1. **Flash the toolkit firmware.** `ServoToolKit` ships its own MCU image
   (`ElectronBot-fw-servo-toolkit.hex`). Flash it onto the head MCU; it
   temporarily replaces the normal app firmware.

2. **Connect ONE servo.** Because un-provisioned servos may share the default
   address, only one may be on the bus while you assign its ID.

3. **Set parameters** in the GUI:
   - **I2C ID / ADDR** - assign from the table above.
   - **Init / zero angle** - move the joint to its mechanical neutral and store.
   - **PID gains** - Kp/Ki/Kv/Kd (firmware defaults: Kp=10, Kd=50, Ki=Kv=0).
   - **Torque limit** - default 0.5; raise carefully if the joint stalls.

4. **Repeat** for all six joints, one at a time.

5. **Re-flash the normal app firmware** (`ElectronBot-fw.hex`).

## I2C command reference (legacy/5.Docs/Images/robot9.png / firmware)

| Opcode | Meaning |
|---|---|
| 0x01 | set target angle |
| 0x02 | set velocity |
| 0x03 | set torque |
| 0x11 / 0x12 | read angle / velocity |
| 0x21 | set + save I2C ID |
| 0x22..0x25 | set PID Kp / Ki / Kv / Kd |
| 0x26 | save torque limit |
| 0x27 | save initial angle |
| 0xff | enable / disable motor |

The slave reply always echoes the current angle.

## Notes

- Servo feedback is a **potentiometer on ADC** (not a magnetic encoder),
  linearly calibrated (~250..3000 -> 0..180 deg). If a joint reads wrong angles,
  re-check its calibration range.
- After calibration, verify with `check_robot.py` and a small motion test before
  running the full app.
