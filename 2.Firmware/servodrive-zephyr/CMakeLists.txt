# ServoDrive firmware (Zephyr): one ElectronBot joint controller.
cmake_minimum_required(VERSION 3.20.0)

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(servodrive C)

target_sources(app PRIVATE
  src/main.c
  src/app.c
  src/config.c
  src/dce.c
  src/i2c_target.c
  src/motor.c
  src/pot.c
  src/servo.c
)
