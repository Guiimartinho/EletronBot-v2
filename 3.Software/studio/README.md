# ElectronBot Studio

The robot in 3D in your browser: move it, change its face, and make it moves of your own.
It drives the robot on USB or, without one, an emulated robot. It runs on Windows 10/11
and Linux, and does for this version what Electron Studio, on Unity, does for the original.

![The Studio: taking the robot by an arm, changing its face, playing a move and seeing the mechanism inside](studio.webp)

## Start

```bash
cd 3.Software/studio
pip install -r requirements.txt     # Python 3.10 or later: aiohttp, numpy, pillow, segno
python studio.py
```

The [modes](#use) need more packages. If other projects share your Python, give the robot its own:
`python -m venv .venv`, then `.venv\Scripts\activate` (Windows) or `source .venv/bin/activate` (Linux), before
the lines above.

The page opens at <http://127.0.0.1:8023/>, in English or Portuguese. Nothing comes from the
internet. The robot is the one on USB if there is one, or else an emulated one:

| Option | What it does |
|---|---|
| `--robot usb`, `usb:VVVV:PPPP`, `loopback` | This robot only. `loopback` is the emulated one |
| `--sdk PATH` | The [host SDK](../electronbot-sdk/README.md#build)'s library. A robot on USB needs it; the emulated robot also works without it |
| `--lan` | Lets other devices in [from the start](#from-the-phone), not only when the page is told to. Their pages show the code for the next one |
| `--key KEY` | The key for those devices. Without it, there is a new one each time |
| `--address HOST:PORT` | Where those devices find it, when that is not this computer's own address: [in a container](#on-a-server) |
| `--moves FOLDER` | Where your moves are saved, and what you write for the modes, such as a password (`my-moves/`, here) |
| `--port N`, `--no-browser` | Another port; do not open the page |

A robot on USB starts with its motors off, because nobody knows how its joints were left.
Turn them on at the top of the page: it holds the position it is in and goes on from there.

## Use

- **Move it.** Take the robot by the head, the body or an arm, or use the sliders. Drag the
  background to turn around it. *See inside* shows the servos, the gears and the boards.
- **Its face.** Click an expression, choose the eyes' colour, or drop a picture or a GIF on
  the robot. The eyes follow the mouse, blink, and look around when nothing happens.
- **Moves.** Click one to play it. It also opens in the time line, with a curve for each joint.
- **Make a move from poses.** Put the robot in a pose and press *Add pose*, once for each
  pose. Drag a pose in the time line to change when it happens; click it to change the pose
  or the expression.
- **Record a move.** Press *Record* and move the robot. With a real robot and its motors off,
  move its arms by hand: the Studio records what the joints measure.
- **React to you**, in *Modes*: the robot looks to where your hand goes, waves back, and feels it
  when you lift it, shake it or put it down. Its joints answer only when nobody else is using
  them, and not in your hands. It needs [this project's firmware](../../2.Firmware/electronbot-zephyr/README.md#what-it-notices);
  with the emulated robot, buttons do as the hand does.
- The other **modes** turn on programs that make the robot do more, each in its own folder:
  [*Imitate you*](../mimic/), the [*Voice assistant*](../voice-assistant/), [*React to the computer*](../pc-events/) and
  [*Home Assistant*](../home-assistant/). They use the API below, like any other program.
- **What it shows on its own**, with no computer: the tab of that name puts your pictures, GIFs and
  videos on the microSD card in its head, for now and then or as its answer to something it
  notices. *What it shows now* keeps an expression, or the picture on the display. It needs
  [firmware 3.1](../../2.Firmware/electronbot-zephyr/README.md#on-its-own), and videos need
  `pip install opencv-python`; what it takes of a video is its first 50 seconds, without the sound.
- **A new firmware for the robot**, through the cable that it is on: click on *Robot on USB*, at the
  top of the page, and then on *Update the firmware…*. It takes about half a minute, and if the new
  one does not work the robot goes back to the one it had. The file is the `.bin` of the CI's report, or
  [your own build's](../../2.Firmware/electronbot-zephyr/README.md#build). It needs firmware 3.2,
  [put in with its bootloader](../../6.Tests/bring-up/SETUP.md#1-put-the-firmware-in).
- *Save* puts the move in `my-moves/`, as JSON; *Export* downloads it. A move dropped on the
  robot opens.

### From the phone

*Phone*, at the top of the page, lets other devices in and shows a QR code. Point the phone's camera
at it, on the same Wi-Fi network: the same page opens there, and a finger moves the robot.

- The code has the Studio's address and a key: whoever has them moves the robot. Turning it off
  puts everyone out, and the next code has another key.
- Other devices do all that this page does, except turning on the modes that are programs, because
  some use the camera or the microphone, changing the robot's firmware, and letting others in.
- Windows may ask whether Python can use the network: allow it on private networks.
- The connection is not encrypted. Use it on a network that you trust.

### On a server

On a computer that is always on, the Studio opens in every browser of the network. With
[Docker](https://docs.docker.com/engine/install/), in this folder:

1. Write a key of your own in a file named `.env`: `EBSTUDIO_KEY=a-key-of-yours`. Use letters and digits, and
   nothing that is easy to guess.
2. `docker compose up -d --build`
3. Open `http://SERVER:8023/?key=a-key-of-yours`, with the server's name or address.

The browser remembers the key for 30 days, and *Phone* shows the code for the next device.

- **The robot** is an emulated one, which rests while nobody uses it: 1 % of one processor core, and 40 MB. For
  one on the server's USB, uncomment its lines in [`compose.yaml`](compose.yaml); that has not been tried yet.
- **Every browser is another device**, and [some things](#from-the-phone) are not for those. The modes that are programs
  run on your computer, where the camera and the microphone are, and move the server's robot:

  ```bash
  python 3.Software/mimic/mimic.py --studio "http://SERVER:8023/?key=a-key-of-yours"
  ```

  The server gets what the robot has to do, not the camera's picture or the sound. With that address in the
  variable `EBSTUDIO_URL`, no program needs `--studio`.
- **Your moves** are in the volume `electronbot-studio-moves`. They stay when the container is made again, as step 2
  does after an update.
- `EBSTUDIO_PORT=8080`, also in `.env`, is another port.
- `docker compose down --rmi all` removes it. With `-v`, your moves too.

## What keeps the robot safe

Whatever asks for a movement, the engine sends the robot only positions that:

- are in the joints' ranges;
- get there under a top speed for each joint, starting and stopping gently;
- keep an arm raised beside the head open. In the CAD model a closed one reaches the head
  ([clearance table](../../4.CAD-Model/STATUS.md#animation-verified)), so the arm opens before it goes up there
  and closes after it is down.

When the Studio closes, the robot goes to the middle and its motors are turned off. If it
crashes, [the firmware](../../2.Firmware/electronbot-zephyr/README.md#protecting-the-robot) does that a second later. A joint that meets something and gives
way, or whose servo does not answer, says so next to its slider.

## API

Any program can do what the page does. `POST /api/COMMAND` takes a JSON object:

| Command | Arguments | |
|---|---|---|
| `joints` | `{"body": 30, "head": -5}` | Degrees. It ends a move being played, unless it has `"soft": true`. The joints: `head`, `left_roll`, `left_pitch`, `right_roll`, `right_pitch`, `body` ([ranges](../electronbot-sdk/README.md#use)) |
| `center`, `stop` | | All joints to 0; stop where it is |
| `face` | `{"expression": "happy", "seconds": 3}` | Without `seconds`, until it changes again |
| | `{"look": [0.5, 0]}` | Where the eyes look, -1 to 1: right, down |
| | `{"color": "#5fd7ff"}` | The eyes' colour; `null` for white |
| `speak` | `{"level": 0.7}` | How loud it is speaking now, 0 to 1: the eyes follow. Send it many times a second |
| `play` | `{"name": "wave", "loop": false}` | A move by its name, or `{"move": {...}}` |
| `pause`, `seek` | `{"on": true}`, `{"t": 1.2}` | Of the move being played |
| `record` | `{"on": true}`, then `{"on": false, "title": "Mine"}` | The second one answers with the move |
| `motors` | `{"on": true}` | |
| `react` | `{"on": true}` | Whether it answers by itself to what it notices. The Studio remembers it |
| `notice` | `{"event": "wave"}` | Have the emulated robot notice something: `up`, `down`, `left`, `right`, `near`, `away`, `clockwise`, `counterclockwise`, `wave`, `picked_up`, `put_down`, `shaken` |
| `app` | `{"name": "mimic", "on": true, "camera": "0"}` | Turn one of the modes on or off. Only from this computer |
| `door` | `{"on": true}` | Let other devices in, or not. Only from this computer. The address is in the state, in `door`; with `--lan`, for the other devices too |
| `robot` | `{"where": "usb"}` | Change to another robot: `auto`, `usb`, `usb:VVVV:PPPP`, `loopback` |
| `card` | `{"text": "14:30", "title": "Meeting", "icon": "calendar", "color": "#5fd7ff", "seconds": 5}` | A few words on the display. Icons: `battery`, `bell`, `calendar`, `check`, `chip`, `clock`, `cross`, `home`, `light`, `message`, `music`, `warm`, `warning` |
| `picture` | An image as the body, `?seconds=5` | On the display. `clear` takes it, or a card, away |

```bash
curl -X POST http://127.0.0.1:8023/api/play -d '{"name": "wave"}'
curl -X POST http://127.0.0.1:8023/api/picture --data-binary @photo.jpg
```

- `GET /api/state` has the joints (and what is wrong with them, in `trouble`), the expression, the move, the connection,
  the robot's `firmware` (in `robot`; empty with the original one), and what the robot noticed, in `senses`: the last `event`, a `count` that changes with each, whether it is `held` in somebody's
  hands, and its `accel`eration (forwards, to its left, up, in g). `GET /api/face.png` is
  what is on the display; `GET /api/info`, the joints, the expressions and the moves there are.
- `GET`, `PUT` and `DELETE /api/moves/NAME` read, save and delete a move.
- `GET /api/clips` says what is on the card in the robot's head: `{"card": {"size", "free"}, "clips": [{"name",
  "size", "event"}], "note"}`, the card in KB and each clip in bytes. With no card, `card` is `null` and `note` says why:
  `no_card`, `old_firmware` or `no_robot`. `POST /api/clips?event=wave&title=party.gif`, with a picture, an animation, a video or a
  [clip](../electronbot-sdk/README.md#clips) as the body, puts one there; with no body, what the display shows. Without
  `event`, it is for now and then. It answers with the clip's `name`, for `DELETE /api/clips/NAME`; meanwhile, `clip` in the state
  goes from 0 to 1.
- `POST /api/firmware`, with the firmware's file as the body, updates the robot and answers when it is back, with the
  `version` it has then. Only from this computer. Meanwhile, `update` in the state is `{"version", "sent"}`: the one that is on
  its way, and how much has gone, from 0 to 1; at 1, the robot is restarting.
- The WebSocket at `/api/ws` sends the state and the display thirty times a second. It takes
  the same commands: `{"do": "joints", "body": 30}`; with an `"id"`, it answers. It also says when the `moves`
  or the `clips` change.
- What is wrong comes back as `{"error": "..."}`.
- From Python, `ebstudio/client.py` does all this with nothing else to install:

  ```python
  from ebstudio.client import Client
  Client().call("play", name="wave")
  ```

  For a Studio on another computer, give `Client()` the address that its page shows in *Phone*.

**Who may use it.** Programs and browsers on this computer. Another device needs to be
[let in](#from-the-phone), and the key, in the address (`?key=...`) or as `Authorization: Bearer KEY`.
Web sites open in the same browser are refused.

## Moves

```json
{"format": 1, "name": "yes", "title": "Yes", "loop": false,
 "keys": [{"t": 0.0, "joints": {"head": 0}, "face": "happy"},
          {"t": 0.3, "joints": {"head": 12}},
          {"t": 0.6, "joints": {"head": 0}}]}
```

A key says where some joints are at a time (seconds, degrees), and may change the expression.
Between keys the joints go smoothly, and never beyond them. A joint that no key names stays
where it was.

## Files

| Path | What |
|---|---|
| `ebstudio/engine.py` | Runs the robot, 30 times a second: joints, face, moves, recording |
| `ebstudio/joints.py` | The joints' ranges and speeds, and the rule for raised arms |
| `ebstudio/reflexes.py` | What the robot does by itself when it notices something |
| `ebstudio/faces.py` | Draws the eyes: 18 expressions, from numbers, after the original ones by [oooooohmygosh](https://space.bilibili.com/38053181) |
| `ebstudio/cards.py` | Icons and words for the round display |
| `ebstudio/moves.py`, `ebstudio/moves/` | The moves' format and curves; the 14 that come with it |
| `ebstudio/clips.py` | Clips for the robot's card: from a file, or from an expression |
| `ebstudio/link.py` | The robot: the host SDK's, or an emulated one in Python |
| `ebstudio/sdk.py` | Finds the host SDK's Python |
| `ebstudio/server.py` | The page and the API |
| `ebstudio/door.py` | Lets other devices in |
| `ebstudio/client.py` | The API for Python programs |
| `ebstudio/apps.py` | Starts and stops the modes, and keeps what you write for them |
| `ebstudio/web/` | The page: plain JavaScript, no build step. `vendor/` has [three.js](https://threejs.org) (MIT) |
| `Dockerfile`, `compose.yaml` | The Studio [on a server](#on-a-server) |
| `tools/build_model.py` | Makes the 3D model from the CAD export and the boards' pictures |
| `tools/build_three.py` | Bundles three.js, pinned and checked |

## Tests

```bash
pip install pytest pytest-cov
python -m pytest 3.Software/studio
```

They run the engine with a clock moved by hand, the server with real requests, and the page's
arithmetic in Node.js against the engine's and the CAD animation's. Those in Node.js, and the
one with the SDK, are skipped where there is none. [STATUS.md](STATUS.md) says what is verified.
