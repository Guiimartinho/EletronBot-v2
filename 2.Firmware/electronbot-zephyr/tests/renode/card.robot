*** Comments ***
The head firmware for the real board with a microSD card (tests/card/make_card.py) in the
emulated STM32F405's SDIO: it reads it with DMA, 4 bits at a time, and shows its clips. It
writes to it in the same way.

Run: renode-test --variable HEX:path/to/merged.hex --variable CARD:path/to/card.img card.robot

*** Settings ***
Resource            machine.resource

*** Variables ***
${CARD}             ${EMPTY}

*** Test Cases ***
Finds The Clips On The Card
    Create Board
    Execute Command    machine SdCardFromFile @${CARD} sysbus.sdmmc 8388608 False "card"
    Start Emulation
    Wait For Line On Uart    GC9A01 ready
    Wait For Line On Uart    a card of 7 MB
    Write Line To Uart    eb card
    Wait For Line On Uart    a card of 7 MB, 7 MB free; its clips:
    Wait For Line On Uart    other: 1
    Wait For Line On Uart    near: 2
    Wait For Line On Uart    wave: 1
    Wait For Line On Uart    picked_up: 1
    Provides    mounted

Shows One Of Them
    Requires    mounted
    Write Line To Uart    eb card nobody
    Wait For Line On Uart    no such clip
    Write Line To Uart    eb card wave
    # Its three pictures stay for 0.9 s, and nothing is wrong with them.
    Should Not Be On Uart    <wrn>    timeout=4
    Write Line To Uart    eb card
    Wait For Line On Uart    the last one: 230 KB at \\d+ KB/s    treatAsRegex=true
    Write Line To Uart    eb face
    Wait For Line On Uart    neutral: \\d+ pictures    treatAsRegex=true

Leaves A File That Is Not A Clip
    Requires    mounted
    Write Line To Uart    eb card shaken
    Wait For Line On Uart    not a clip
    Write Line To Uart    eb face
    Wait For Line On Uart    neutral: \\d+ pictures    treatAsRegex=true

Reads What Comes Before The Driver Looks
    [Documentation]    This card sends its data in no time, and the emulator tells the firmware so
    ...    at its next step. With steps this small that is right after the command, before the
    ...    driver has seen the answer to it: what a busy robot does to a real card.
    Requires    mounted
    Execute Command    emulation SetGlobalQuantum "0.000001"
    Write Line To Uart    eb card test
    Wait For Line On Uart    ok: 64 KB written at \\d+ KB/s, and read back at \\d+ KB/s    timeout=1    treatAsRegex=true

Goes On When It Is Taken Out
    [Documentation]    While it still writes what it got, and the driver waits until it is ready.
    Requires    mounted
    # One that is taken out while it is read has 3 s to go on with its data (at 24 MHz).
    ${wait}=    Execute Command    sysbus ReadDoubleWord 0x40012C24
    Should Be Equal As Integers    ${wait.strip()}    72000000
    Execute Command    sysbus.sdmmc TakenOutWhileItWrites true
    Write Line To Uart    eb card test
    Wait For Line On Uart    the card does not take it (-5)
    Write Line To Uart    eb card
    Wait For Line On Uart    no card, or not one with a FAT file system
    Execute Command    machine SdCardFromFile @${CARD} sysbus.sdmmc 8388608 False "another"
    Write Line To Uart    eb card test
    Wait For Line On Uart    ok: 64 KB written
    Write Line To Uart    eb card
    Wait For Line On Uart    wave: 1

Writes To It And Reads It Back
    Requires    mounted
    Write Line To Uart    eb card test
    Wait For Line On Uart    ok: 64 KB written at \\d+ KB/s, and read back at \\d+ KB/s    treatAsRegex=true
    # What was there is as it was.
    Write Line To Uart    eb card
    Wait For Line On Uart    a card of 7 MB, 7 MB free; its clips:
    Wait For Line On Uart    other: 1
    Wait For Line On Uart    near: 2
    Wait For Line On Uart    wave: 1
    Write Line To Uart    eb card wave
    Should Not Be On Uart    <wrn>    timeout=4
    Write Line To Uart    eb card
    Wait For Line On Uart    the last one: 230 KB at \\d+ KB/s    treatAsRegex=true
