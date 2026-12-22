*** Comments ***
The board on Renode (electronbot_f405.repl) with the firmware in ${ELF}.

*** Variables ***
${ELF}              ${EMPTY}
${PLATFORM}         ${CURDIR}/electronbot_f405.repl

*** Keywords ***
Create Board
    Execute Command    include @${CURDIR}/STM32F4SDIO.cs
    Execute Command    mach create "electronbot"
    Execute Command    machine LoadPlatformDescription @${PLATFORM}
    Execute Command    sysbus LoadELF @${ELF}
    Create Terminal Tester    sysbus.usart1    timeout=20
