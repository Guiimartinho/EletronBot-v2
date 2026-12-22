# Phase 1 - Status

| Item | Status | Notes |
|---|---|---|
| Controllers (body yaw, head pitch, presence) | **Verified** | Unit tests |
| Face detectors (YuNet, Haar) | **Verified** | They find drawn faces at three sizes, and nothing on an empty wall, on OpenCV 4.13 and 5.1 |
| Tracking between detections | **Verified** | CSRT, KCF and MIL (OpenCV 5.1 contrib, in the CI), and the template tracker (any OpenCV) |
| Reactive eyes on the display | **Verified** | Gaze, blinks, moods; `assets/eyes.jpg` is the neutral face |
| Closed loop with the emulator | **Verified** | In the CI's 14 s run (see the CI report) the face is found in every frame the person is in view, with no false faces and under 1 px median error, and the body settles within 2 deg of the person |
| Robot link (`robot.py`, through the host SDK) | **Verified** against the SDK's library and the robot it emulates | On Windows 10 (the SDK built with Visual Studio and with MinGW-w64) and on Linux (the CI): the set-points, the motors' flag and the RGB image reach the robot, the joints come back a frame later, and the robot is closed on every way out. **Not run against a robot** |
| Virtual-camera output | **Verified** with a stand-in `pyvirtualcam` | The real backends need OBS Studio (Windows) or `v4l2loopback` (Linux) |
| Model download (`models/fetch.py`) | **Verified** | Pinned to a commit, SHA-256 checked; the CI downloads it |
| End-to-end on the robot | **Pending hardware** | Needs the robot given to the SDK (WinUSB or the udev rule) and calibrated |

**Verified here:**
- the control laws;
- detection and tracking on synthetic frames;
- the whole app against an emulated robot and camera;
- the app against the SDK's library, on Windows 10 and Linux, with the robot the SDK emulates.

**Needs the hardware:**
- opening the robot over USB;
- the robot's camera, and the virtual camera with OBS or `v4l2loopback`;
- tuning `yaw_sign`, `pitch_sign`, `gaze_x_sign` and `cam`.

Use `--sim` and `--no-robot` first, then
[`../../6.Tests/bring-up/check_robot.py`](../../6.Tests/bring-up/check_robot.py) to validate the connection.
