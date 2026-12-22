# ElectronBot head firmware: Zephyr port

A Zephyr RTOS port of the ElectronBot **head** firmware (STM32F405RGT6). It replaces the original CubeMX/HAL and FreeRTOS super-loop. Programs written for the original robot keep working:
- the USB identity (VID, PID, strings) and the bulk endpoints are the original's;
- so is the framing of the face stream;
- so are the I2C messages to the joints.

One thing changes on USB: the robot no longer calls itself a serial port, so Windows 10 and 11 install its driver (WinUSB) by themselves and Linux leaves it alone ([USB](#usb)).

What the port adds is a driver model that can be tested: the same sources run on the real board, on Renode and against emulated hardware on `native_sim`.

> Scope: the head board only. The ServoDrive joint MCU (STM32F042, 6 KB RAM) keeps its original firmware. See [`../servodrive-zephyr`](../servodrive-zephyr) for the Zephyr reference port for a larger MCU.

Status: [`STATUS.md`](STATUS.md).

## What the host expects

The host SDKs (the original `ElectronBotSDK-LowLevel` with `USBInterface.dll`, and [`3.Software/electronbot-sdk`](../../3.Software/electronbot-sdk)) talk a custom raw-bulk protocol:

- One face frame is 240x240x3 = **172800 bytes**, sent in **4 chunks**.
- For each chunk, the host:
  1. reads **32 bytes** on EP 0x81 (the joint angles);
  2. writes **84x512 = 43008** image bytes on EP 0x01;
  3. writes a **224-byte tail**: 192 image bytes plus 32 extra bytes.

  `4 x (43008 + 192) = 172800`.
- The 32-byte extra block is `enable` followed by 6 little-endian float joint set points.

The original leaves the last 7 of those 32 bytes at zero, in both directions. This firmware uses them when byte 25 is `0xEB`, so nothing changes for programs that do not know about it:

| Byte | From the host | From the robot |
|---|---|---|
| 25 | `0xEB`: the next byte counts | `0xEB`: so do these |
| 26 | How long to hold the pose with no frames coming, in tenths of a second; 0: for ever | Bits 0 to 5: the joint is blocked and gave way. Bit 6: at rest, because the host went quiet. Bit 7: [in somebody's hands](#what-it-notices) |
| 27 | 0 | Bits 0 to 5: the joint's servo does not answer. Bit 6: the gesture sensor does not; bit 7: the motion sensor |
| 28 | 0 | Bits 0 to 3: the last [thing it noticed](#what-it-notices); 0: nothing yet. Bits 4 to 7: one more with each, from 15 back to 0 |
| 29 to 31 | 0 | The acceleration forwards, to its left and up: signed, in 1/64 g. Standing still it is 0, 0, 64 |

Between two frames a program may also send a **message**: which firmware is this, which clips are [on the card](#on-its-own), add this one, remove that one, here is [another firmware](#a-new-firmware-over-usb). The original firmware does not know them; a robot whose `bcdDevice` is 3.10 or later does. [`src/protocol.h`](src/protocol.h) describes them, and the host SDK sends them.

## USB

The original DLL claims interface 0, then writes to 0x01 and reads from 0x81. It never sets a configuration and never resets the device. The host SDK looks for the interface with those two endpoints.

The original firmware described itself as a serial port (ST's CDC-ACM class) around the two endpoints. No program used the port, but the systems treated it as one: Windows bound its serial driver, so each PC needed Zadig before any program could open the robot; Linux bound `cdc_acm`, and ModemManager probed the "modem" with AT commands through the frame endpoint.

This firmware keeps what the programs use and drops the serial port:

| | Original | This firmware |
|---|---|---|
| VID, PID, strings, packet size, power | 1001:8023, *Pengzhihui*, *ElectronBot@PZH* | Same |
| Device class | CDC (0x02) | Given by the interface (0x00) |
| Interfaces | 0: CDC control, interrupt endpoint 0x82; 1: CDC data, bulk 0x01 and 0x81 | 0: vendor specific (0xFF), bulk 0x01 and 0x81 |
| bcdUSB, BOS descriptor | 2.00, none | 2.01, with Microsoft OS 2.0 descriptors |
| bcdDevice | 2.00 | 3.20 |

The Microsoft OS 2.0 descriptors ask Windows (8.1 and later) for WinUSB and give the robot the device interface GUID `{DF142955-4F48-4B70-8F65-8BAA37DDA6D3}`, which libusb opens it by. On Linux and macOS no driver takes a vendor-specific interface, so the program that opens the robot gets it. The original tools still find their interface and endpoints; they need the libusb-win32 driver, bound with Zadig, as before.

[`tests/legacy_reference.py`](tests/legacy_reference.py) extracts the original descriptors from the legacy sources. The tests compare what this firmware keeps from them byte for byte, and read the rest (the BOS descriptor and the Microsoft OS 2.0 descriptor set) on a virtual USB bus as Windows reads them.

## Protecting the robot

The original passes the host's set-points straight to the servos. This firmware checks them on the way (`CONFIG_EB_SAFETY`, on by default), whatever program sent them:

- **Nothing jumps.** Each joint has a top speed (`src/joints.c`): head 150°/s, arms 170 (opening) and 500 (raising), body 300. The motors start from where the joints are. The movement goes on by itself between frames, so one frame is still enough to send the robot somewhere.
- **A raised arm stays open.** In the CAD model a closed arm reaches the head above about 135° of pitch ([clearance table](../../4.CAD-Model/STATUS.md#animation-verified)). From 125° up, the arm opens before it goes on, up to 15° of roll; it closes only after it is down.
- **A blocked joint gives way.** When a servo has been far from where it was told to be for 1.2 s, it stops pushing and stays where it is, until the host sends the joint somewhere else.
- **It rests when the program is gone.** With no frames for 30 s, or for the time the host asks for, the joints go to the middle and the motors go off. The next frame turns them on again. When the USB connection itself is lost, that happens at once.
- **It does not stay stuck.** The chip's watchdog restarts a firmware that stops going round its loop for 4 s, and the motors are turned off at the start.

The times are in `Kconfig`. The speeds and the time for a blocked joint are choices to be tuned on the robot. With `CONFIG_EB_SAFETY=n` the joints behave as in the original; the CI tests both.

## What it notices

The board in the chest has a gesture sensor (PAJ7620U2) and a motion sensor (MPU6050), which the original firmware does not use. This one reads them (`CONFIG_EB_SENSES`, on by default) and tells the host what happened. What the robot does about it is the host's business: with [the Studio](../../3.Software/studio/README.md#use) it looks at your hand, waves back, and gets dizzy when it is shaken.

| Number | What | How it knows |
|---|---|---|
| 1, 2, 3, 4 | A hand passes up, down, to the left, to the right, as seen by who stands in front of the robot | The gesture sensor recognises it. It also reports the start of a longer gesture as one of these, so they wait for 0.35 s |
| 5, 6, 7, 8 | A hand comes near, goes away, goes round clockwise or counterclockwise | The gesture sensor |
| 9 | A hand waves | The gesture sensor, or three passes in a row |
| 10 | Somebody lifted the robot | A hand leans it to all sides, all the time. On a table it only turns about the vertical, with its own waist |
| 11 | Somebody put it down | No hand is as still as a table |
| 12 | Somebody shook it | Five hard pushes, each against the one before |

- **What the robot moves itself is not a hand.** While an arm or the waist moves, and for 0.4 s after, it does not listen to the gesture sensor.
- **The servos come first.** The sensors are on their I2C bus. Reading them takes a tenth of it, less than 2 ms at a time, in a thread that the display and the USB never wait for.
- **It does without them.** A sensor that does not answer is reported to the host and asked again every few seconds.

The thresholds are at the top of [`src/senses.c`](src/senses.c). They were chosen on a simulated robot and wait for a real one.

## On its own

With no program on the PC, or no PC at all, the robot shows a face of its own (`CONFIG_EB_LIFE`, on by default). It opens its eyes, blinks, looks around, and has a whim now and then, such as a wink. It answers to [what it notices](#what-it-notices) as with [the Studio](../../3.Software/studio/README.md#use), but only with its face: the motors stay off, and the joints are free for a hand. After 5 minutes with nothing to notice it falls asleep, and half an hour later its display goes off, until a hand or somebody who moves it wakes it up.

The first frame of a program takes its place. It comes back when [the program is gone](#protecting-the-robot).

**It also shows your pictures and animations**, from a microSD card in the slot of its head, which the original firmware does not use:

- Each one is a clip, a file that ends in `.ebc`, in the card's folder `faces`. [The Studio](../../3.Software/studio/README.md#use) makes them and sends them over USB, and so does [the host SDK](../../3.Software/electronbot-sdk/README.md#clips). Or copy them to the card in a computer.
- One named after something the robot notices is its answer to that: `wave.ebc`, `picked_up.ebc`, `shaken.ebc`. With `wave-2.ebc`, `wave-3.ebc` and so on it chooses among them. Any other name is for its whims.
- The card has to be FAT32 or FAT16, as those of up to 32 GB are when they are new. Larger ones come as exFAT, which it cannot read, and have to be formatted again.
- The card can be put in or taken out at any time. The robot looks for one every 20 s, and when a program asks.
- A clip that does not get there whole leaves the card as it was.

## A new firmware over USB

To change the original's firmware takes a programmer, wired to the board in the head. This one changes through its USB cable (`CONFIG_EB_UPDATE`), from [the Studio](../../3.Software/studio/README.md#use) or with [the host SDK](../../3.Software/electronbot-sdk/README.md#a-new-firmware) (`electronbot-cli update`), in about half a minute:

1. The robot writes the file in the half of its flash that is not running, as it arrives.
2. It checks that all of it is there and undamaged (its SHA-256), and that it is for this board.
3. It lets go of its joints and restarts. The bootloader, [MCUboot](https://docs.mcuboot.com/), swaps the two firmwares and starts the new one.

It is made so that the robot always has a firmware that works:

- **The cable or the power goes away.** While the file arrives, the robot keeps the firmware it has. While the bootloader swaps them, it goes on where it was when the power is back.
- **The new firmware does not work.** It is on trial until a program on the PC has read an answer from it: then the next update can come too. The SDK reads one as soon as the robot is back. If nobody does in 2 minutes (`CONFIG_EB_TRIAL_S`), or if it hangs before that, the robot restarts and the bootloader puts the old one back.

It takes any firmware that was built for this board, with no signature: whoever has the robot may put their own in it. [`src/protocol.h`](src/protocol.h) has the messages.

| Flash | What is there |
|---|---|
| 0x08000000, 64 KB | The bootloader |
| 0x08020000, 384 KB | The firmware that runs, of up to 256 KB |
| 0x08080000, 512 KB | The next one while it arrives, and later the one there was before |

The bootloader itself goes in with a programmer, [once](#build).

## Source map

| File | Role |
|---|---|
| `src/protocol.h/.c` | Wire-protocol constants, the 32-byte extra-block codec |
| `src/usb_link.h/.c` | USB device (`device_next`): one vendor interface with the original endpoints, the Microsoft OS 2.0 descriptors, two receive buffers, events to the stream |
| `src/stream.h/.c` | The chunk state machine: telemetry, LCD stripes, joint updates, resync |
| `src/display.h/.c` | GC9A01 on SPI1: the original init sequence, stripes written with DMA |
| `src/servo_bus.h/.c` | I2C master to the six ServoDrive boards (original 5-byte messages) |
| `src/joints.h/.c` | The joint table (addresses, servo and model ranges) and the angle mapping |
| `src/robot.h/.c` | Joint set points, motors, telemetry, going to rest |
| `src/motion.h/.c` | [What protects the robot](#protecting-the-robot): speeds, raised arms, blocked joints |
| `src/senses.h/.c` | [What it notices](#what-it-notices): from the sensors' readings to events. Only the arithmetic |
| `src/sensors.h/.c` | Reads the two sensors, with Zephyr's drivers |
| `src/life.h/.c` | What it does [on its own](#on-its-own): glances, answers, whims, sleep. Only the decisions |
| `src/face.h/.c` | Draws the eyes, a few rows at a time: the Studio's 18 expressions |
| `src/solo.h/.c` | Has that face, or a clip, on the display while no program sends frames |
| `src/clip.h/.c` | Reads a clip, in pieces of any size |
| `src/card.h/.c` | The microSD card: reads its clips, adds and removes them |
| `src/card_driver.c` | What ST's driver of the card lacks when the robot is busy, or when the card is taken out |
| `src/messages.h/.c` | Answers a program's messages, in a thread of its own: a card may take its time |
| `src/update.h/.c` | [A new firmware](#a-new-firmware-over-usb): writes it to the flash, checks it, and ends its trial |
| `src/watchdog.h/.c` | The chip's independent watchdog |
| `src/shell.c` | Debug shell on USART1 (`eb ...`) |
| `src/main.c` | Boot order of the original |
| `sysbuild.conf`, `sysbuild/` | The bootloader that is built with it |
| `VERSION` | This firmware's version |
| `boards/electronbot/electronbot_f405/` | The board (Zephyr hardware model v2), and the places in its flash |
| `dts/bindings/` | The GC9A01 panel binding (`electronbot,gc9a01-panel`) |

## Board

All pins come from the original CubeMX project (`legacy/2.Firmware/ElectronBot-fw/ElectronBot-fw.ioc`).

| Function | Pins | Notes |
|---|---|---|
| USB | OTG HS with an external ULPI PHY: CK PA5, D0 PA3, D1 PB0, D2 PB1, D3 PB10, D4 PB11, D5 PB12, D6 PB13, D7 PB5, STP PC0, DIR PC2, NXT PC3 | High speed |
| LCD (GC9A01) | SPI1 SCK PB3, MOSI PA7; DC PB4, RES PB6, CS PB7; backlight PA11 | 42 MHz; TX on DMA2 stream 3 channel 3, as in the original |
| Joints | I2C1 SCL PB8, SDA PB9 | 100 kHz |
| Gesture and motion sensors | The same I2C bus: PAJ7620U2 at 0x73, MPU6050 at 0x68 | Their interrupt lines are not wired |
| microSD card | SDIO: D0 to D3 PC8 to PC11, CK PC12, CMD PD2 | 4 bits at 24 MHz, on DMA2 stream 6 channel 4. The original firmware does not use it |
| Debug | USART1 TX PA9, RX PA10 | 115200 baud, console and shell |

Clocks: an 8 MHz HSE, with the PLL set to 168 MHz SYSCLK and 48 MHz on the Q output.

Memory: the two receive buffers and the card's blocks need the 128 KB that DMA reaches, so the threads' stacks are in the other 64 KB (CCM; `src/stacks.h`).

## Differences from the original

The wire behaviour is the same, and so is what the programs see on USB ([USB](#usb) has what changes for the systems). The joints move under [the protections above](#protecting-the-robot), and the display is not left with the last picture when a program ends ([On its own](#on-its-own)). The other changes only matter when something goes wrong:

1. **A missing joint does not freeze the head.** The original retries each I2C transfer forever, so one unplugged ServoDrive stops the LCD and USB as well. Here the retries are bounded (`CONFIG_EB_SERVO_*_ATTEMPTS`), and a joint that does not answer is marked offline and counted.
2. **The telemetry is right when a set point is out of range.** The original keeps the servo angle and the model angle in the same field. When a set point falls outside a joint's range, no command is sent, and the previous model angle gets converted a second time. Here the two are kept apart.
3. **The stream resynchronises.** If the host stops in the middle of a frame (a killed process, an unplugged cable), the firmware goes back to chunk 0 after `CONFIG_EB_RESYNC_TIMEOUT_MS` without traffic. The original keeps counting from where it was. A malformed transfer is dropped and counted, and is not shown on the LCD.
4. **A debug shell** on USART1:
   - `eb status` shows the stream counters, and each joint: where it is, where it was sent, blocked or not answering;
   - `eb senses` shows what the sensors measure, and the last thing the robot noticed;
   - `eb servo get|set|enable|config <joint> ...` drives one joint, including setting a new I2C ID and gains;
   - `eb lcd fill <rrggbb>` fills the LCD, and `eb face <name>` shows an expression;
   - `eb card` shows what is on the microSD card, `eb card <event>` one of its clips, and `eb card test` writes a file, reads it back and says how fast the card is;
   - `eb update` shows which firmware runs and whether it is on trial, and `eb restart` restarts the chip;
   - `eb watchdog` stops feeding the watchdog, to see it restart the chip.

The DMA overlap matches the original: while one buffer goes to the LCD, the next chunk arrives in the other.

## Build

You need `west` and the Zephyr SDK (only the ARM toolchain). This repository is not a Zephyr workspace by itself: the manifest [`west.yml`](west.yml) brings Zephyr v4.5.1, CMSIS, the STM32 HAL and MCUboot next to the app.

```bash
pip install west
west init -l 2.Firmware/electronbot-zephyr     # the workspace is 2.Firmware/
cd 2.Firmware
west update --narrow -o=--depth=1
west packages pip --install                    # what the build itself needs
west build --sysbuild -b electronbot_f405 electronbot-zephyr
```

`--sysbuild` builds the bootloader too. In `build/`:

| File | What it is for |
|---|---|
| `electronbot-zephyr/zephyr/zephyr.signed.bin` | [Updating a robot over USB](#a-new-firmware-over-usb): `electronbot-cli update` |
| `merged_electronbot_f405_stm32f405xx.hex` | A robot that has no bootloader yet: both of them, for a programmer. [The setup guide](../../6.Tests/bring-up/SETUP.md#1-put-the-firmware-in) has the command |

`west flash` writes both too, with an ST-Link (OpenOCD, or `--runner stm32cubeprogrammer`). Without `--sysbuild` the firmware is alone in the flash, and only a programmer changes it.

The CI does the same in a container, and its report has the two files: see [`6.Tests/ci`](../../6.Tests/ci).

## Tests

| Level | What | How |
|---|---|---|
| Reference | The original's descriptors, LCD init table and protocol layout, as read from its sources | `python -m pytest 2.Firmware/electronbot-zephyr/tests` |
| Emulated hardware | [`tests/stream`](tests/stream), on `native_sim`. The firmware's own sources run against an emulated GC9A01 (SPI), six emulated ServoDrives (I2C) and a USB host on a virtual bus. The host does what `USBInterface.dll` does, and one case hands the bus to the host SDK's own protocol code (`3.Software/electronbot-sdk/src/eb_protocol.c`). 27 cases: enumeration, descriptors (the BOS descriptor and the Microsoft OS 2.0 set as Windows reads them), LCD init, frames on the LCD, joints, enable, out-of-range set points, malformed transfers, host restart mid-frame, a missing servo, the host SDK, its own face before, between and after programs, messages between the frames, a clip that goes to the card, and a new firmware with the restart after it. The LCD memory is saved as an image. | `west twister -T 2.Firmware -p native_sim` |
| Emulated servos | [`tests/safety`](tests/safety), on `native_sim`. The joint code against six emulated ServoDrives that can be anywhere, get stuck or be missing. 16 cases: random set-points, nothing jumps, arms, one frame only, the program gone and back, blocked joints, the motors off, a restart. | The same command |
| Emulated sensors | [`tests/senses`](tests/senses), on `native_sim`. A simulated robot that stands on a table where somebody types and knocks, dances, is lifted, carried, shaken and put down; and Zephyr's own drivers reading an emulated PAJ7620U2 and MPU6050. 14 cases: no false alarms, hundreds of lifts and shakes, one gesture told from another, its own arms and waist, a sensor that is missing or stops answering, the servos on the same bus. | The same command |
| Its own face | [`tests/life`](tests/life), on `native_sim`. The drawing against the Studio's own, and hours of what the robot does with nobody there: 12 cases. The expressions are saved as an image. | The same command |
| Emulated card | [`tests/card`](tests/card), on `native_sim`. A card that a computer wrote ([`make_card.py`](tests/card/make_card.py)), with clips made by the converter. 26 cases: every pixel of them on the emulated display, damaged files, a slow card, one that is pulled out, one that is full; and clips that come from the PC, are replaced, and are removed. | The same command |
| Emulated flash | [`tests/update`](tests/update), on `native_sim`. Firmware files from MCUboot's own tool ([`make_firmware.py`](tests/update/make_firmware.py)), and a flash whose sectors can fail. 15 cases: pieces of any size and out of order, one bit wrong anywhere, half a file, one for another board, the largest, sizes that lie, the trial and its end. | The same command |
| Emulated MCU | [`tests/renode`](tests/renode): the bootloader and the firmware for the real board on Renode's STM32F4 model. It boots, brings the LCD up over SPI with DMA, survives an empty I2C bus, shows its face and answers on the shell; and the watchdog restarts it when it is stuck. With the same card in its SDIO, it shows a clip, writes a file and reads it back, also when the data comes at the worst moment, and goes on when the card is taken out while it writes. The real bootloader swaps two firmwares, goes on with it after the power went away, and undoes one that hangs. | `renode-test --variable HEX:<merged.hex> tests/renode/head.robot`; `card.robot` with `--variable CARD:<card.img>` too, and `update.robot` with `--variable UPDATES:<folder>` |

The CI runs all of them, with coverage of the firmware sources.

## Hardware acceptance

The test that remains, on the real head: Windows 10 installs WinUSB by itself, and the host software drives this firmware as it drives the original: `electronbot-cli` and `check_robot.py`, the webcam app ([`3.Software/webcam-follow`](../../3.Software/webcam-follow)), and the original `Sample.exe` (with libusb-win32 bound by Zadig). Then another build of this firmware goes in over USB. See [`6.Tests/bring-up`](../../6.Tests/bring-up).
