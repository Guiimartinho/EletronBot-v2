# ServoDrive firmware: Zephyr port

A Zephyr port of the ServoDrive firmware, the controller of one ElectronBot joint. It keeps:
- the same I2C commands and answers;
- the same control law;
- the same settings and defaults.

A board running it takes the place of an original ServoDrive on the head's bus.

> **The original board keeps its original firmware.** Its STM32F042 has 6 KB of RAM, too little for Zephyr: see [`1.Hardware/servodrive-v2/DESIGN.md`](../../1.Hardware/servodrive-v2/DESIGN.md). This port targets a larger MCU, by default a NUCLEO-G431RB (STM32G431), as the base for a respun joint board.

Status: [`STATUS.md`](STATUS.md).

## What it does

Every 5 ms (200 Hz, the original's TIM14 interrupt) the firmware:
1. reads the potentiometer;
2. turns the reading into an angle;
3. runs the DCE position controller;
4. drives the H-bridge.

The head sends 5-byte commands, `[opcode, payload x4]`, and reads a 5-byte answer, `[opcode, float32 little-endian]`:

| Opcode | Command | Answer bytes 1-4 | Stored in flash |
|---|---|---|---|
| 0x01 | Set point, degrees | Angle | |
| 0x02 | Velocity set point (used only by the kv term) | Velocity | |
| 0x03 | Torque limit, fraction of full PWM | Angle | |
| 0x11 | Get the angle | Angle | |
| 0x12 | Get the velocity | Velocity | |
| 0x21 | New I2C id: payload byte 1, the 8-bit form. Taken right after this answer. | Angle | yes |
| 0x22-0x25 | kp, ki, kv, kd | Angle | yes |
| 0x26 | Torque limit | Angle | yes |
| 0x27 | Set point at power-up | Angle | yes |
| 0xff | Motor on (payload byte 1 = 1) or off | Not updated: those of the previous answer | |

**Control law** ([`src/dce.c`](src/dce.c), from the original `motor.cpp`):

```
error  = angle - set point
output = kp*error + ki*sum(error) + kv*sum(velocity error) + kd*(error - previous error)
```

Both sums are clamped to ±500 and the output to the torque limit (fraction × 1000). A positive output drives H-bridge channel 2, which turns the joint towards smaller angles. Like the original, the controller runs while the motor is off and gets 0 as the measured velocity.

**Settings** ([`src/config.c`](src/config.c)): the original `BoardConfig_t`, kept as one entry of Zephyr's settings in the flash storage partition. These are the defaults, written on the first boot as the original does:

| Setting | Default |
|---|---|
| I2C id | 12 (7-bit address 0x06, the body joint) |
| Set point at power-up | 90° |
| Torque limit | 0.5 |
| Potentiometer | 250..3000 counts over 0..180° |
| Gains | kp 10, ki 0, kv 0, kd 50 |
| Motor at power-up | off |

## Differences from the original

1. **The velocity is measured.** The original never updates it, so 0x12 always answers 0. Here it is the angle change per control period, in degrees.
2. **NaN and infinite payloads are ignored.** In the original, a NaN set point gets into the controller's error sum, which nothing clears until the board restarts, and a NaN gain would be stored in flash. An id whose 7-bit address would be 0 (the general call) is refused too.
3. **No waiting in an interrupt.** The original waits for the head's read inside the DMA interrupt. Here the answer is simply ready when the read comes.
4. **Commands are framed by the transfer.** A write shorter than 5 bytes is dropped and a sixth byte is refused. The original's DMA counts bytes across writes, so after a short write the next command would be read out of step.

## Board

[`boards/nucleo_g431rb.overlay`](boards/nucleo_g431rb.overlay) puts everything on the Arduino header:

| Function | NUCLEO-G431RB | Original ServoDrive (STM32F042) |
|---|---|---|
| H-bridge | TIM3 CH1 PA6 (D12), CH2 PA7 (D11), 48 kHz | TIM3 CH1 PA6, CH2 PA7, 48 kHz |
| Potentiometer | ADC1 IN1 PA0 (A0), 12-bit | ADC IN4 PA4, 12-bit |
| Head bus (I2C target) | I2C1 SCL PB8 (D15), SDA PB9 (D14) | I2C1 SCL PA9, SDA PA10 |

The `electronbot,servodrive` node ([binding](dts/bindings/electronbot,servodrive.yaml)) ties these to the firmware, so another board only needs its own overlay. The kernel tick has to divide the 5 ms control period evenly; a build-time check enforces it.

## Build

In the Zephyr workspace of the head firmware (see [its README](../electronbot-zephyr/README.md#build)):

```bash
cd 2.Firmware
west build -b nucleo_g431rb servodrive-zephyr
west flash
```

## Tests

| Level | What | How |
|---|---|---|
| Reference | The original control law in Python against the emulated joint: the default gains settle it without overshoot | `python -m pytest 2.Firmware/servodrive-zephyr/tests` |
| Closed loop | [`tests/control`](tests/control), on `native_sim`, with 11 cases: the commands and their answers, the control law, the torque limit, the settings and their defaults, the address change, and malformed commands. See below. | `west twister -T 2.Firmware -p native_sim` |

In the closed-loop test, the firmware's own sources run against:
- an emulated joint: a motor of up to 600°/s at full PWM, read through a potentiometer on the ADC emulator;
- the head firmware's own servo bus code ([`servo_bus.c`](../electronbot-zephyr/src/servo_bus.c)) as the I2C controller.

The CI runs both, builds for `nucleo_g431rb`, and measures coverage.
