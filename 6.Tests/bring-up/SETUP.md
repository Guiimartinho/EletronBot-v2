# Phase 0 - Bring-up & Setup

This gets a freshly built ElectronBot to the point where a PC can talk to it:
the display shows what the PC sends, and the servos are calibrated. The PC
runs **Windows 10 or 11, or Linux**; every step works on both unless it says
otherwise.

## 0. What you need

- [ ] The robot, assembled, and a USB cable to the PC.
- [ ] The host SDK, built once: see [its README](../../3.Software/electronbot-sdk/README.md#build).
      On Windows you can instead take the `electronbot.dll` and
      `electronbot-cli.exe` that the CI cross-compiles (its report links them).
- [ ] Python 3.9 or later, of the same architecture as the SDK library (a
      64-bit library needs a 64-bit Python): for `check_robot.py` and the
      webcam app.
- [ ] An ST-Link V2 (or V2-1), to put the firmware in over SWD. With our firmware, only the
      first time.
- [ ] For the servo calibration: a 3.3 V USB-serial adapter for the head
      board's debug port (with our firmware, on any system), or Windows (for
      the original ServoToolKit).
- [ ] For the webcam app's virtual camera (Phase 1): OBS Studio on Windows;
      the `v4l2loopback` kernel module on Linux.
- [ ] If you like, a microSD card of up to 32 GB, for the pictures that the robot shows
      [on its own](../../2.Firmware/electronbot-zephyr/README.md#on-its-own).

## 1. Put the firmware in

The SDK drives both firmwares, ours and the original one.

- **Ours** (Zephyr), with its bootloader: `electronbot-head-3.2.0.hex` from the CI's report, or
  [your own build](../../2.Firmware/electronbot-zephyr/README.md#build)'s
  `merged_electronbot_f405_stm32f405xx.hex`. This erases the whole chip first, as the bootloader
  keeps its notes where another firmware may have left something:

  ```bash
  openocd -f interface/stlink.cfg -f target/stm32f4x.cfg \
          -c "init; reset halt; stm32f2x mass_erase 0; program electronbot-head-3.2.0.hex verify reset exit"
  ```

  Later firmwares go in [through the USB cable](#later-firmwares-over-usb).
- **The original**, prebuilt:
  `legacy/6.Tests/TestDisplayUSB/_Released/STM32F4 Firmware/ElectronBot-fw.hex`.

  ```bash
  openocd -f interface/stlink.cfg -f target/stm32f4x.cfg \
          -c "program ElectronBot-fw.hex verify reset exit"
  ```

OpenOCD runs on both systems. On Linux the ST-Link needs the udev rules that
come with the `openocd` package.

## 2. Let the PC open the robot

The running firmware is USB device **1001:8023** (`ElectronBot@PZH`). Our
firmware is a plain USB device that asks Windows for the WinUSB driver
itself. The original firmware describes itself as a serial port, so the
system gives it to its serial driver; the SDK needs it instead.

### Windows 10 and 11

**With our firmware there is nothing to do.** Plug in the robot: Windows
installs WinUSB for it, and Device Manager lists it under *Universal Serial
Bus devices* (as *ElectronBot@PZH* or *WinUsb Device*).

If this PC met the robot before, with the original firmware or with a driver
bound by Zadig, Windows may keep that driver. In Device Manager, right-click
the robot (a *USB Serial Device* under *Ports (COM & LPT)*, or under
*libusb-win32 devices*), choose *Uninstall device*, tick *Delete the driver
software for this device* when it is offered, and plug the robot in again.

**With the original firmware**, bind WinUSB to the robot once:

1. Plug in the robot, with its firmware running (not the bootloader).
2. Open [Zadig](https://zadig.akeo.ie/), then *Options > List All Devices*.
3. Pick *ElectronBot@PZH* (USB ID 1001 8023).
4. Pick **WinUSB** and click *Replace Driver*.

The original tools (`Sample.exe`, the AutoHotkey demos) need the
libusb-win32 driver instead, with either firmware: bind it the same way,
picking *libusb-win32*. This SDK needs WinUSB.

### Linux

```bash
sudo cp 3.Software/electronbot-sdk/udev/70-electronbot.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules
```

Then plug the robot in again. The rule lets the user at the computer open
the robot. With our firmware no driver takes the robot. With the original
one, the kernel's serial driver (`cdc_acm`) takes it when it is plugged in
and the SDK detaches it when it opens the robot; the rule keeps ModemManager
from probing it.

## 3. Check the link

```bash
electronbot-cli check       # one black frame, motors off; prints the firmware's version and the six joint angles
electronbot-cli pattern     # colour bars with a moving line (150 frames)
electronbot-cli senses      # what it notices: pass a hand in front of its chest, lift it, shake it
electronbot-cli clips       # what is on the microSD card in its head, if there is one
```

`electronbot-cli` is in the SDK's build folder (`build/Release/` with Visual
Studio). When it fails, it says why: no robot on USB, the driver, or the
permissions. Then check the Python side, which the webcam app uses:

```bash
python 6.Tests/bring-up/check_robot.py
```

It lists the cameras (the robot's camera is one of them), loads the SDK,
connects, sends a black frame with the motors off, prints the joint
angles, and says whether the gesture and motion sensors answer. Each step says ok or FAIL, and what to do about a FAIL. The CI runs it
against the robot the SDK emulates (`--robot loopback`).

### Later firmwares, over USB

With our firmware in the robot, the next one needs no programmer. The file is
`electronbot-head-VERSION.bin` from the CI's report, or your own build's `zephyr.signed.bin`:

```bash
electronbot-cli update electronbot-head-3.3.0.bin
```

[The Studio](../../3.Software/studio/README.md#use) does it too. If the new one does not work, the
robot goes back to the one it had
([how](../../2.Firmware/electronbot-zephyr/README.md#a-new-firmware-over-usb)).

## 4. Calibrate the servos

Each joint board is an I2C slave, and its address says which joint it is. New
boards all have the same address, so you give each its address **one servo at
a time**. [`calibrate-servos.md`](calibrate-servos.md) has the joints, their
addresses, the PID values of the original robot and both procedures:

- **With our firmware**, from any system: the shell on the head board's debug
  port (`eb servo config ...`), through any serial terminal.
- **With the original tools** (Windows): ServoToolKit, with its own firmware
  image on the head board.

## Definition of Done

- [ ] `electronbot-cli check` answers, and `electronbot-cli pattern` shows on
      the display.
- [ ] `check_robot.py` says PASS.
- [ ] `electronbot-cli senses`: on the table the acceleration is about 0, 0, 1 and it says
      *standing still*; it names a wave, a hand to the left and one to the right, as you see
      them; it says *picked up* and *put down*. If a side is wrong, the sensor is not mounted
      as the CAD model has it: see `src/sensors.c` in the firmware.
- [ ] With no program on the PC, the robot opens its eyes, blinks, and looks at a hand.
- [ ] With a microSD card: `eb card test` on the debug port says *ok*, and a clip sent with
      `electronbot-cli send` is on the display when its time comes, or with `eb card <event>`.
- [ ] Another build of our firmware goes in over USB, and `electronbot-cli check` answers after
      it. Then once more, taking the cable out while the robot restarts: when it is back in, the
      robot works, with one or the other.
- [ ] All six servos respond and are calibrated.
- [ ] Power holds when several servos move (no brown-out, no disconnect).

Then Phase 1 ([`3.Software/webcam-follow`](../../3.Software/webcam-follow/README.md))
is ready to run.
