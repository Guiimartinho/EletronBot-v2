*** Comments ***
The head firmware for the real board (electronbot_f405), on Renode's STM32F4
model: it boots, brings the LCD up over SPI with DMA, finds no servos on the
I2C bus without hanging, nor a microSD card, shows its own face, and answers on the
debug shell.

Run: renode-test --variable HEX:path/to/merged.hex head.robot

*** Settings ***
Resource            machine.resource

*** Keywords ***
LED Should Be
    [Arguments]    ${led}    ${state}
    ${value}=    Execute Command    ${led} State
    Should Contain    ${value}    ${state}

*** Test Cases ***
Boots And Starts The LCD
    Create Board
    Start Emulation
    Wait For Line On Uart    ElectronBot head firmware
    Wait For Line On Uart    GC9A01 ready
    LED Should Be    gpioPortA.backlight    True
    LED Should Be    gpioPortB.lcd_cs    False
    LED Should Be    gpioPortB.lcd_reset    True
    Provides    booted

Missing Servos And Card Do Not Stop The Firmware
    Requires    booted
    Write Line To Uart    eb servo get 1
    Wait For Line On Uart    no answer
    Write Line To Uart    eb status
    Wait For Line On Uart    chunks 0 frames 0
    Wait For Line On Uart    motors off
    Wait For Line On Uart    joint 6 (body): 0.0, set to 0.0, no answer from its servo
    Write Line To Uart    eb card
    Wait For Line On Uart    no card
    Provides    running

With No Program On The PC It Shows Its Own Face
    Requires    running
    Write Line To Uart    eb face
    Wait For Line On Uart    neutral: \\d+ pictures, the last one drawn in \\d+ us    treatAsRegex=true
    Write Line To Uart    eb face dizzy
    Wait For Line On Uart    dizzy: \\d+ pictures, the last one drawn in \\d+ us    treatAsRegex=true
    Write Line To Uart    eb face nobody
    Wait For Line On Uart    expressions: neutral excited sad

The Watchdog Restarts A Stuck Firmware
    Requires    running
    # Fed, it never bites.
    Test If Uart Is Idle    6
    Write Line To Uart    eb watchdog
    Wait For Line On Uart    restarts in
    Wait For Line On Uart    ElectronBot head firmware    timeout=10
    Wait For Line On Uart    GC9A01 ready
    Write Line To Uart    eb status
    Wait For Line On Uart    motors off
