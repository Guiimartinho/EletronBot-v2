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
| bcdDevice | 2.00 | 3.00 |

The Microsoft OS 2.0 descriptors ask Windows (8.1 and later) for WinUSB and give the robot the device interface GUID `{DF142955-4F48-4B70-8F65-8BAA37DDA6D3}`, which libusb opens it by. On Linux and macOS no driver takes a vendor-specific interface, so the program that opens the robot gets it. The original tools still find their interface and endpoints; they need the libusb-win32 driver, bound with Zadig, as before.

[`tests/legacy_reference.py`](tests/legacy_reference.py) extracts the original descriptors from the legacy sources. The tests compare what this firmware keeps from them byte for byte, and read the rest (the BOS descriptor and the Microsoft OS 2.0 descriptor set) on a virtual USB bus as Windows reads them.

## Source map

| File | Role |
|---|---|
| `src/protocol.h/.c` | Wire-protocol constants, the 32-byte extra-block codec |
| `src/usb_link.h/.c` | USB device (`device_next`): one vendor interface with the original endpoints, the Microsoft OS 2.0 descriptors, two receive buffers, events to the stream |
| `src/stream.h/.c` | The chunk state machine: telemetry, LCD stripes, joint updates, resync |
| `src/display.h/.c` | GC9A01 on SPI1: the original init sequence, stripes written with DMA |
| `src/servo_bus.h/.c` | I2C master to the six ServoDrive boards (original 5-byte messages) |
| `src/joints.h/.c` | The joint table (addresses, servo and model ranges) and the angle mapping |
| `src/robot.h/.c` | Joint set points, enable, telemetry |
| `src/shell.c` | Debug shell on USART1 (`eb ...`) |
| `src/main.c` | Boot order of the original |
| `boards/electronbot/electronbot_f405/` | The board (Zephyr hardware model v2) |
| `dts/bindings/` | The GC9A01 panel binding (`electronbot,gc9a01-panel`) |

## Board

All pins come from the original CubeMX project (`legacy/2.Firmware/ElectronBot-fw/ElectronBot-fw.ioc`).

| Function | Pins | Notes |
|---|---|---|
| USB | OTG HS with an external ULPI PHY: CK PA5, D0 PA3, D1 PB0, D2 PB1, D3 PB10, D4 PB11, D5 PB12, D6 PB13, D7 PB5, STP PC0, DIR PC2, NXT PC3 | High speed |
| LCD (GC9A01) | SPI1 SCK PB3, MOSI PA7; DC PB4, RES PB6, CS PB7; backlight PA11 | 42 MHz; TX on DMA2 stream 3 channel 3, as in the original |
| Joints | I2C1 SCL PB8, SDA PB9 | 100 kHz |
| Debug | USART1 TX PA9, RX PA10 | 115200 baud, console and shell |

Clocks: an 8 MHz HSE, with the PLL set to 168 MHz SYSCLK and 48 MHz on the Q output.

## Differences from the original

The wire behaviour is the same, and so is what the programs see on USB ([USB](#usb) has what changes for the systems). These changes only matter when something goes wrong:

1. **A missing joint does not freeze the head.** The original retries each I2C transfer forever, so one unplugged ServoDrive stops the LCD and USB as well. Here the retries are bounded (`CONFIG_EB_SERVO_*_ATTEMPTS`), and a joint that does not answer is marked offline and counted.
2. **The telemetry is right when a set point is out of range.** The original keeps the servo angle and the model angle in the same field. When a set point falls outside a joint's range, no command is sent, and the previous model angle gets converted a second time. Here the two are kept apart.
3. **The stream resynchronises.** If the host stops in the middle of a frame (a killed process, an unplugged cable), the firmware goes back to chunk 0 after `CONFIG_EB_RESYNC_TIMEOUT_MS` without traffic. The original keeps counting from where it was. A malformed transfer is dropped and counted, and is not shown on the LCD.
4. **A debug shell** on USART1:
   - `eb status` shows the stream counters;
   - `eb servo get|set|enable|config <joint> ...` drives one joint, including setting a new I2C ID and gains;
   - `eb lcd fill <rrggbb>` fills the LCD.

The DMA overlap matches the original: while one buffer goes to the LCD, the next chunk arrives in the other.

## Build

You need `west` and the Zephyr SDK (only the ARM toolchain). This repository is not a Zephyr workspace by itself: the manifest [`west.yml`](west.yml) brings Zephyr v4.5.1, CMSIS and the STM32 HAL next to the app.

```bash
pip install west
west init -l 2.Firmware/electronbot-zephyr     # the workspace is 2.Firmware/
cd 2.Firmware
west update --narrow -o=--depth=1
west build -b electronbot_f405 electronbot-zephyr
west flash                                     # ST-Link (OpenOCD), or --runner stm32cubeprogrammer
```

The CI does the same in a container: see [`6.Tests/ci`](../../6.Tests/ci).

## Tests

| Level | What | How |
|---|---|---|
| Reference | The original's descriptors, LCD init table and protocol layout, as read from its sources | `python -m pytest 2.Firmware/electronbot-zephyr/tests` |
| Emulated hardware | [`tests/stream`](tests/stream), on `native_sim`. The firmware's own sources run against an emulated GC9A01 (SPI), six emulated ServoDrives (I2C) and a USB host on a virtual bus. The host does what `USBInterface.dll` does, and one case hands the bus to the host SDK's own protocol code (`3.Software/electronbot-sdk/src/eb_protocol.c`). 15 cases: enumeration, descriptors (the BOS descriptor and the Microsoft OS 2.0 set as Windows reads them), LCD init, frames on the LCD, joints, enable, out-of-range set points, malformed transfers, host restart mid-frame, a missing servo, the host SDK. The LCD memory is saved as an image. | `west twister -T 2.Firmware -p native_sim` |
| Emulated MCU | [`tests/renode`](tests/renode): the ELF for the real board on Renode's STM32F4 model. It boots, brings the LCD up over SPI with DMA, survives an empty I2C bus and answers on the shell. | `renode-test --variable ELF:<zephyr.elf> tests/renode/head.robot` |

The CI runs all three, with coverage of the firmware sources.

## Hardware acceptance

The test that remains, on the real head: Windows 10 installs WinUSB by itself, and the host software drives this firmware as it drives the original: `electronbot-cli` and `check_robot.py`, the webcam app ([`3.Software/webcam-follow`](../../3.Software/webcam-follow)), and the original `Sample.exe` (with libusb-win32 bound by Zadig). See [`6.Tests/bring-up`](../../6.Tests/bring-up).
