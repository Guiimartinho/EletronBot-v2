*** Comments ***
The head firmware for the real board with a microSD card (tests/card/make_card.py) in the
emulated STM32F405's SDIO: it reads it with DMA, 4 bits at a time, and shows its clips. It
writes to it in the same way.

Run: renode-test --variable ELF:path/to/zephyr.elf --variable CARD:path/to/card.img card.robot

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
