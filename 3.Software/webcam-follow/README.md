# Face-Tracking Webcam (ElectronBot v2 - Phase 1)

Turn ElectronBot into a webcam that physically follows your face:
- The robot's waist (body yaw, joint **j6**, +/-90 deg) turns to keep your face centered horizontally.
- The head (joint **j1**, +/-15 deg) tilts towards your face.
- The round display shows eyes that look at you, blink, and smile when you arrive.

No joint can tilt the camera, so the vertical axis of the picture is re-centered digitally. The processed feed is exposed as a **virtual camera** for Zoom / Teams / OBS.

Everything runs on the PC, on **Windows 10/11 or Linux**, and drives the robot through the host SDK ([`3.Software/electronbot-sdk`](../electronbot-sdk/README.md)) from Python. An emulator (`--sim`) runs the whole app with no hardware at all.

## Architecture

```
camera -> detector every N frames + tracker in between -> body yaw (j6) + head pitch (j1)
                                                       -> eyes on the display
                                                       -> virtual camera / preview / recording
```

| File | Role |
|---|---|
| `main.py` | the loop (`App`: one camera frame in, joints and display out) and the CLI |
| `camera.py` | camera or video input |
| `detector.py` | face detectors: YuNet (OpenCV's CNN) and Haar |
| `tracker.py` | the detector every N frames, a visual tracker (CSRT / KCF / MIL / template) in between |
| `controller.py` | horizontal error -> body yaw; vertical position -> head pitch, with a nod on arrival; presence |
| `face.py` | the robot's face: reactive eyes, or a static image |
| `robot.py` | the robot, through the host SDK's Python binding |
| `vcam.py` | virtual-camera output + digital vertical re-centering |
| `outputs.py` | preview window, recording (`.gif`, `.webp` or a video), JSON log |
| `sim.py` | the emulator: a robot that behaves like the SDK and the firmware, and its camera in a room with a person |
| `config.py` | all tunables |
| `models/fetch.py` | downloads the YuNet model (pinned to a commit, checked against its SHA-256) |
| `tests/` | unit tests, the closed loop against the emulator, and the app against the SDK's library and the robot it emulates |

## Prerequisites

To run against the robot, follow [`6.Tests/bring-up/SETUP.md`](../../6.Tests/bring-up/SETUP.md) (Phase 0). In short:

1. **The host SDK**, built once (see [its README](../electronbot-sdk/README.md#build)), or on Windows the build the CI makes. The app finds it in the SDK's build folder, in `$ELECTRONBOT_SDK`, or where `--sdk` says.
2. **The robot given to the SDK**: on Windows, nothing with our firmware (it asks for WinUSB itself), WinUSB bound with Zadig with the original one; on Linux, the SDK's udev rule.
3. **Servos calibrated.**
4. **A virtual-camera backend**: OBS Studio on Windows; on Linux the `v4l2loopback` module (`sudo apt install v4l2loopback-dkms`, then `sudo modprobe v4l2loopback exclusive_caps=1 card_label=ElectronBot`).
5. **Python** of the same architecture as the SDK library (64-bit with the 64-bit library).

Run the Phase-0 check first: `python ../../6.Tests/bring-up/check_robot.py`.

`--no-robot` and `--sim` need none of this, and run on any OS.

## Install

```bash
pip install -r requirements.txt
python models/fetch.py    # the YuNet face detector (230 KB): optional, recommended
```

`requirements.txt` installs `opencv-contrib-python`. If plain `opencv-python` is already installed, uninstall it first (`pip uninstall opencv-python`), because the two packages share the `cv2` module.

The app also works with plain OpenCV, with fewer options:
- The YuNet detector works.
- Of the trackers, only MIL and the template tracker are available (no KCF or CSRT).
- From OpenCV 5 on, the Haar detector is missing.

## Run

```bash
python main.py                    # full run against the robot
python main.py --no-robot         # vision + virtual cam only (no hardware)
python main.py --sim --preview --no-vcam   # the emulator: no hardware at all
python main.py --preview          # also show a local debug window ('q' quits)
python main.py --detector yunet   # auto (default) | yunet | haar
python main.py --tracker csrt     # auto (default) | csrt | kcf | mil | template | none
python main.py --face static      # show assets/eyes.jpg instead of the reactive eyes
python main.py --cam 1            # override the camera index
python main.py --source clip.mp4  # a video file instead of a camera
python main.py --record run.webp --log run.json --frames 300
python main.py --robot loopback   # the robot the SDK emulates, with a real camera
python main.py --sdk PATH         # the SDK library, or its folder
```

On success it prints `Robot connected!`, starts the virtual camera and says which device to pick in your meeting app: *OBS Virtual Camera* on Windows, the `v4l2loopback` device on Linux. Ctrl+C stops it; the joints go back to the middle and the eyes stay open.

When the robot does not connect, the app prints the SDK's reason, which says what to do (the cable, the driver, the permissions). When the robot stops answering during a run, the app says so and goes on with the camera.

## How it works

- **Detection and tracking.** The detector runs every `detect_every` (5) frames, and a visual tracker follows the face on the frames in between. A track the detector has not confirmed for `max_unconfirmed` (15) frames is dropped.
  - `auto` detector: YuNet when its model is there, otherwise Haar.
  - `auto` tracker: CSRT, then KCF, then the template tracker.
- **Body (j6).** Velocity-style control on the horizontal error, with a deadzone, smoothing, a rate limit and a clamp. When no face is in view, the body drifts back to the middle.
- **Head (j1).** The head tilts towards the face's height: 10 deg for a face at the edge of the image, smoothed, clamped to +/-12 deg. When someone arrives it nods once. "Arriving" means a face appears after more than `reacquire_s` (1 s) without one.
- **Eyes.** They are drawn in the style of the original expressions (white on black). They:
  - follow the person;
  - blink every 2.5 to 6 s;
  - smile for 1.2 s when someone arrives;
  - look around when nobody is in view, and get sleepy after 15 s.
- **The face goes with every frame.** The eyes change from frame to frame, so the app sends the display image with every sync. The original SDK swapped two frame buffers at every `Sync()`, so an image set once alternated with black; the first version of this app tripped on that. The new SDK keeps what was set.

## First-run calibration

- **`yaw_sign`** (in `config.py`): with your face to one side, check whether the waist turns to *center* you. If it turns away, flip `yaw_sign` to `-1`.
- **`pitch_sign`**: with your face above the center of the image, the head should tilt up. If it tilts down, flip `pitch_sign`.
- **`gaze_x_sign`**: the eyes should look towards you. If they look away, flip it.
- **Oscillation**: increase `deadzone`/`ema`, or reduce `kp`/`max_rate`.
- **Camera index**: the robot camera may not be index `0`; `check_robot.py` lists candidates, or use `--cam N`.

## The emulator

`python main.py --sim --preview --no-vcam` runs the whole app against `sim.py`:
- **The robot** behaves like the SDK and the firmware: what was set stays set, the joints move at a servo's speed, and a set-point outside a joint's range is ignored.
- **The camera** looks into a room around the robot, and its view turns with the body. Its frames come upside down, as the real camera is mounted.
- **The person** is drawn so that both detectors find them. Over 14 s they stand 25 deg to the right, walk to 30 deg left (a little higher), leave for 2.5 s, and come back 10 deg to the right (lower).

`--log` adds where the person really was to every frame. The CI runs the emulator at every build and shows the result in its report: charts of the person and the robot, and an animation of what the app saw.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests/ -v
```

What the tests cover:
- **Logic:** the controllers.
- **Vision:** the detectors on drawn faces, and every tracker.
- **The eyes:** gaze, blinks and moods.
- **The emulator**, and the app in a closed loop with it. The loop tests check that the app:
  - turns to the person and follows them across the room;
  - drifts back when alone, and welcomes the person back;
  - tilts the head;
  - never sends a black frame to the display.
- **The command line**, and the virtual camera (with a stand-in `pyvirtualcam`).
- **The model download**, using local files (no network).
- **`robot.py` and the app against the host SDK's library**, with the robot the SDK emulates (`--robot loopback`): what the app sets is what the robot gets, the joints it reports, and closing it on every way out. The library is the one in `$ELECTRONBOT_SDK`, or one the tests build with CMake.

Some tests are skipped when what they need is missing:
- the YuNet model (`python models/fetch.py`, or set `WEBCAM_FOLLOW_MODELS` to the folder that has it);
- the contrib trackers;
- CMake and a C compiler, to build the SDK library when `ELECTRONBOT_SDK` is not set.

## Known limits (Phase 1)

- Horizontal tracking is mechanical; **vertical is digital only**. The camera is in the torso and no joint tilts it; the head's pitch is an attention cue.
- Each `Sync()` uploads a full frame, so keep the rate ~20-30 Hz.
- The robot camera is ~0.3 MP; digital cropping costs resolution.
