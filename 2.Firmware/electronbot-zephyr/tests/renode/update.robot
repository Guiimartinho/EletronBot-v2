*** Comments ***
A new firmware on the emulated board: the real bootloader swaps it with the old one, and back
if it does not work. There is no USB here (tests/stream has it): the test puts the new one
where the firmware would, and asks for it on the debug shell.

Run: renode-test --variable HEX:path/to/merged.hex --variable UPDATES:folder update.robot
(the folder is make_updates.py's)

The firmware takes 2 s to turn the display on, and the pictures on it are what takes the emulator
the longest: most of this happens before that.

*** Settings ***
Resource            machine.resource

*** Variables ***
${UPDATES}          ${EMPTY}
# The second sector of the second place.
${NEXT}             0x080A0000

*** Keywords ***
Put In The Second Place
    [Arguments]    ${file}
    Execute Command    sysbus LoadBinary @${UPDATES}/${file} ${NEXT}

Get Build
    [Documentation]    Of the firmware that runs, with what else it says of itself.
    [Arguments]    ${more}=${EMPTY}
    Write Line To Uart    eb update
    ${said}=    Wait For Line On Uart    firmware 3\\.\\d+\\.\\d+, build ([0-9a-f]{8})${more}$    treatAsRegex=true
    RETURN    ${said.Groups[0]}

Restart With The New One
    Write Line To Uart    eb update take
    Wait For Line On Uart    a new one starts with the next restart
    Write Line To Uart    eb restart

Cut The Power While They Are Swapped
    [Arguments]    ${milliseconds}
    Wait For Line On Uart    Starting swap    pauseEmulation=true
    Execute Command    emulation RunFor "0.${milliseconds}"
    Execute Command    machine Reset
    Start Emulation

*** Test Cases ***
The Bootloader Starts The Firmware
    Create Board
    Start Emulation
    Wait For Line On Uart    Booting MCUboot
    Wait For Line On Uart    ElectronBot head firmware
    ${old}=    Get Build
    Set Suite Variable    ${OLD}    ${old}
    Write Line To Uart    eb update take
    Wait For Line On Uart    there is none that can be used
    Provides    started
    # The file that people get from the build.
    Put In The Second Place    same.bin
    Restart With The New One
    Wait For Line On Uart    a new firmware, on trial
    ${same}=    Get Build    , on trial
    Should Be Equal    ${same}    ${OLD}

One That Nobody Asks Anything Does Not Stay
    Requires    started
    Put In The Second Place    new.bin
    Restart With The New One
    Wait For Line On Uart    a new firmware, on trial
    ${new}=    Get Build    , on trial
    Should Not Be Equal    ${new}    ${OLD}
    Execute Command    machine Reset
    Wait For Line On Uart    Starting swap
    Wait For Line On Uart    ElectronBot head firmware
    ${back}=    Get Build
    Should Be Equal    ${back}    ${OLD}
    # For good.
    Execute Command    machine Reset
    Should Not Be On Uart    Starting swap    timeout=1
    ${back}=    Get Build
    Should Be Equal    ${back}    ${OLD}

One That Works Stays
    Requires    started
    Put In The Second Place    new.bin
    Restart With The New One
    Wait For Line On Uart    a new firmware, on trial
    ${new}=    Get Build    , on trial
    Write Line To Uart    eb update keep
    Wait For Line On Uart    the new firmware works: it stays
    Execute Command    machine Reset
    Should Not Be On Uart    Starting swap    timeout=1
    ${still}=    Get Build
    Should Be Equal    ${still}    ${new}
    # And the next one can come: a damaged one does not start, a whole one does.
    Put In The Second Place    new.bin
    Execute Command    sysbus.flash WriteByte 0xB0000 0x55
    Write Line To Uart    eb update take
    Wait For Line On Uart    there is none that can be used
    Put In The Second Place    new.bin
    Restart With The New One
    Wait For Line On Uart    a new firmware, on trial
    Wait For Line On Uart    GC9A01 ready

The Power Goes Away While They Are Swapped
    Requires    started
    Put In The Second Place    new.bin
    Restart With The New One
    # The swap goes on where it was: it takes 0.3 s in all.
    FOR    ${milliseconds}    IN    010    100    090    080
        Cut The Power While They Are Swapped    ${milliseconds}
    END
    Wait For Line On Uart    a new firmware, on trial
    # So does the one back.
    Execute Command    machine Reset
    FOR    ${milliseconds}    IN    080    090    100    010
        Cut The Power While They Are Swapped    ${milliseconds}
    END
    Wait For Line On Uart    ElectronBot head firmware
    ${back}=    Get Build
    Should Be Equal    ${back}    ${OLD}

One That Hangs At Once Is Undone
    Requires    started
    Put In The Second Place    stuck.bin
    Restart With The New One
    Wait For Line On Uart    v99.0.1
    # The bootloader's watchdog is still running.
    Wait For Line On Uart    Starting swap    timeout=60
    Wait For Line On Uart    ElectronBot head firmware
    ${back}=    Get Build
    Should Be Equal    ${back}    ${OLD}
