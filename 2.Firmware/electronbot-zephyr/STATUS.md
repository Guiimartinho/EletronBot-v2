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
| What it notices: hands, being lifted, put down and shaken | Works on a simulated robot | `tests/senses`: no false alarm in 200 minutes on tables where somebody types or knocks, or where it dances; 298 of 300 lifts noticed and all of those put down again; 300 of 300 shakes. Zephyr's drivers read emulated chips, with the board's orientation |
| A face of its own while no program sends one: it blinks, looks at a hand, falls asleep, dims the display | Works | `tests/life`: 12 cases, days of its life in a few seconds; `tests/stream`: programs come and go 40 times, and the display never shows half of one and half of the other |
| Clips from the microSD card, instead of the face | Work on simulated cards | `tests/card`: pixel by pixel on the emulated panel; cards that are slow, go away, are swapped, or have files that are no clips. `tests/renode`: the STM32's own SDIO and DMA drivers read a FAT32 card and write to it, on models of both, also when the data comes before the driver looks, and when the card is taken out while it writes |
| Messages from the PC: the firmware's version, the card, and clips that are listed, sent and removed | Work | `tests/stream` with the SDK's own protocol code: between frames, with a slow answer, or with a link that is reset while it answers; `tests/card`: a clip that does not arrive whole, or does not fit, leaves the card as it was |
| A new firmware over USB, that goes back to the old one if it does not work | Works | `tests/stream`: the SDK's own protocol code sends one, and the robot goes to rest and restarts. `tests/update`: it refuses damaged files, halves, and those for another board. `tests/renode`: the real bootloader swaps two firmwares and swaps them back, with the power cut four times in each; a firmware that hangs at once is undone by the watchdog |
| Watchdog | Restarts a stuck firmware | Renode |
| Board pins and clocks | Same as the original CubeMX project | Checked against `ElectronBot-fw.ioc` |
| Builds for `electronbot_f405` | Yes | Zephyr 4.5.1, SDK 1.0.1: about 175 KB of flash (68% of the 256 KB that an update may have), 120 KB of RAM (94%) and 7 KB of the core-coupled RAM (11%). The bootloader: 27 KB of its 64 KB |
| Boots on an emulated STM32F405 | Yes | Renode (`tests/renode`): LCD lines, shell, empty I2C bus, no card and a card. On it, with a card that is read and written, no thread uses more than 52% of its stack |
| Line coverage of the firmware sources | 96% (and 96% of functions) | Twister + lcov in the CI |
| Flashed on the real head | **Not yet** | Needs the hardware: see `6.Tests/bring-up` |

**Not covered by emulation:**
- the OTG HS controller with the ULPI PHY (Renode has no model of it, and `native_sim` uses a virtual controller);
- the real SPI timing at 42 MHz;
- the electrical I2C bus;
- real microSD cards: how fast they are, and whether each one works at 24 MHz with the board's wires;
- the real flash, which takes 1 to 2 s to erase each sector: the half a minute of an update is a sum of the datasheet's times;
- what the gesture sensor recognises, and how a real hand holds and shakes the robot.

**Chosen, not measured:** the joints' top speeds, and how far (10° of the servo, or 40% of its range) and how long (1.2 s) a joint has to be away from its set-point to count as blocked. A servo that is slow, or not calibrated, may need more. So are the thresholds that tell a hand from a table (`src/senses.c`). Which way the sensors point comes from the board's layout, the CAD model and their datasheets.

The first test on the hardware is enumeration (VID 0x1001, PID 0x8023, high speed, WinUSB installed by Windows), then `electronbot-cli check` and `electronbot-cli senses`, and then an update over USB.
