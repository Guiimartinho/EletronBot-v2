# Reacting to the computer

The robot notices what happens on your computer, on Windows 10/11 and Linux:

| What happens | What the robot does |
|---|---|
| **Music** plays, in any program | It finds the beat and dances to it, until the music stops |
| **You leave**: 5 minutes without the keyboard or the mouse | It falls asleep. When you come back it wakes up and waves, or stretches after a long time |
| **A notification** arrives | It raises an arm and shows the program's name |
| **A meeting** of your calendar is about to start | It says which one, 5 minutes before and when it starts |
| **A command** you ran ends | It celebrates, or is sad, and shows how long it took |
| The **hour** strikes | It shows the time |
| The processor or the graphics card has been **at its limit** for half a minute | It pants, at most once in half an hour |
| The **battery** is at 20, 10 and 5 % | It is sad, and shows it |

## Start

```bash
pip install -r 3.Software/pc-events/requirements.txt
```

Then, on the [Studio](../studio/)'s page: *Modes*, *React to the computer*, and choose to what. For the
meetings, write there the address of your calendar in the `.ics` format: in Google Calendar it is the
*secret address in iCal format*, in the calendar's settings; in Outlook on the web, *Shared
calendars*, *Publish a calendar*. Or from a terminal, with the Studio running:

```bash
python 3.Software/pc-events/events.py --sources music,presence
```

| Option | What it does |
|---|---|
| `--sources` | What to watch, with commas: `presence`, `music`, `notifications`, `clock`, `load`, `battery` |
| `--calendar FILE` or `URL` | Tell of the meetings in this `.ics` calendar. It can also be in the variable `EB_CALENDAR` |
| `--away MINUTES` | It sleeps after so long without you (5) |
| `--studio URL` | A Studio [on another computer](../studio/README.md#on-a-server): the address that its page shows in *Phone* |

What a computer does not have, such as a battery, is left out, and the rest works. On Linux,
noticing that you left needs GNOME or `xprintidle`, and notifications need `dbus-monitor`.

### Commands

```bash
python 3.Software/pc-events/run.py pytest -q
python 3.Software/pc-events/run.py -- make -j8
```

The command runs as always, and `run.py` ends with its exit code, so it can go in scripts.
Without the Studio, nothing else happens; one on another computer is found by the variable
`EBSTUDIO_URL`, with the same address as in `--studio`. Anything else can show a card with the
[Studio's API](../studio/README.md#api):

```bash
curl -X POST http://127.0.0.1:8023/api/card -d '{"text": "Deployed", "icon": "check", "color": "#7dffa8"}'
```

## Your privacy

- **The sound** that your computer plays is listened to for its beat, in memory, and is never
  saved. The microphone is not used.
- **Of a notification**, only the program's name: what it says is not read.
- Nothing leaves the computer, except to read a calendar from the address that you give.

## How it finds the beat

Beats start something: a drum, a bass, a chord. The sound is cut in slices of 23 ms, and what
grows from one to the next, in sixteen bands of pitches, says how much starts there. If that comes
back at even times over the last 6 seconds, at the same pace look after look, it is music: speech,
noise and typing do not. The robot is told of each beat 0.12 s before, which is what it takes to
get there. Songs faster than 152 beats a minute are danced every other beat.

| File | What |
|---|---|
| `ebevents/beat.py` | The beat |
| `ebevents/sources.py` | What happens on the computer |
| `ebevents/react.py` | What the robot does about it, and the dances: change them here |
| `ebevents/__main__.py`, `run.py` | The two programs |

## Tests

`python -m pytest 3.Software/pc-events`. The beat is compared with that of songs made by the tests; each source
sees a made-up computer. [STATUS.md](STATUS.md) says what is verified.
