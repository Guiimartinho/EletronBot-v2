# ServoDrive firmware (Zephyr): status

| Item | Status | How it is known |
|---|---|---|
| Zephyr on the original board (STM32F042, 6 KB RAM) | Not possible; the original firmware stays | `1.Hardware/servodrive-v2/DESIGN.md` |
| I2C commands and answers, as the original | Works | The head firmware's own servo bus code against this firmware, on an emulated bus (`tests/control`) |
| Control law, as the original | Works | Unit checks and a closed loop against an emulated joint, in C (`tests/control`) and in Python (`tests/test_dce_reference.py`) |
| Settings in flash, the original's defaults | Works | Stored, reloaded as after a power cycle, first-boot defaults (`tests/control`) |
| New I2C address (0x21) | Works | Answered at the old address, then the new one, kept in flash |
| Builds for `nucleo_g431rb` | Yes | Zephyr 4.5.1: about 55 KB of flash, 12 KB of RAM |
| Runs on a real board | **Not yet** | Needs a NUCLEO-G431RB (or a respun ServoDrive), a motor with a potentiometer and an H-bridge |

**Not covered by emulation:**
- the STM32 I2C target and ADC drivers on the real chip;
- the PWM timing;
- tuning the gains for the real joint. The defaults are the original's, tuned for the original motor and gearbox.
