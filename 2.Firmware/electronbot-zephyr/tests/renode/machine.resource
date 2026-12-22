*** Comments ***
The board on Renode (electronbot_f405.repl) with the bootloader and the firmware in ${HEX}.

*** Variables ***
${HEX}              ${EMPTY}
${PLATFORM}         ${CURDIR}/electronbot_f405.repl

*** Keywords ***
Create Board
    Execute Command    include @${CURDIR}/STM32F4SDIO.cs
    Execute Command    mach create "electronbot"
    # Its clock does not wait for the computer's.
    Execute Command    emulation SetGlobalAdvanceImmediately true
    Execute Command    machine LoadPlatformDescription @${PLATFORM}
    # As a flash is where nothing was written to it.
    Execute Command    sysbus.flash SetRange 0 0x100000 0xFF
    Execute Command    sysbus LoadHEX @${HEX}
    Create Terminal Tester    sysbus.usart1    timeout=20
