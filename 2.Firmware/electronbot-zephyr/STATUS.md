# Head firmware (Zephyr): status

| Item | Status | How it is known |
|---|---|---|
| USB identity and endpoints (VID, PID, strings, bulk 0x01 and 0x81, power) | Same as the original | Compared byte for byte with the legacy sources, on a virtual USB bus (`tests/stream`) |
| One vendor interface with Microsoft OS 2.0 descriptors (WinUSB without Zadig) | Works on the virtual bus | The BOS descriptor and the descriptor set read as Windows reads them, wrong requests stalled (`tests/stream`). Windows itself has not seen the robot yet |
| Face stream (4 chunks, 32-byte status, 224-byte tail) | Works | Emulated host doing what `USBInterface.dll` does, and the host SDK's own protocol code; frames land on the emulated LCD |
| GC9A01 init and stripes (SPI with DMA) | Works | Init table equal to the original's (`tests/test_legacy_reference.py`); emulated panel; Renode |
| Joints over I2C (original 5-byte messages) | Works | Six emulated ServoDrives: set points, enable, out-of-range, missing servo |
| Resync after a host restart in the middle of a frame | Works | `tests/stream` |
| Protections: top speeds, raised arms open, blocked joints, rest when the host is gone | Work | `tests/safety`: 16 cases, with 50,000 random movements; `tests/stream` runs with and without them |
| Watchdog | Restarts a stuck firmware | Renode |
| Board pins and clocks | Same as the original CubeMX project | Checked against `ElectronBot-fw.ioc` |
| Builds for `electronbot_f405` | Yes | Zephyr 4.5.1, SDK 1.0.1: about 114 KB of flash (11%), 108 KB of RAM (85%) |
| Boots on an emulated STM32F405 | Yes | Renode (`tests/renode`): LCD lines, shell, empty I2C bus |
| Line coverage of the firmware sources | 89% (96% of functions) | Twister + lcov in the CI |
| Flashed on the real head | **Not yet** | Needs the hardware: see `6.Tests/bring-up` |

**Not covered by emulation:**
- the OTG HS controller with the ULPI PHY (Renode has no model of it, and `native_sim` uses a virtual controller);
- the real SPI timing at 42 MHz;
- the electrical I2C bus.

**Chosen, not measured:** the joints' top speeds, and how far (10° of the servo, or 40% of its range) and how long (1.2 s) a joint has to be away from its set-point to count as blocked. A servo that is slow, or not calibrated, may need more.

The first test on the hardware is enumeration (VID 0x1001, PID 0x8023, high speed, WinUSB installed by Windows), then `electronbot-cli check`.
