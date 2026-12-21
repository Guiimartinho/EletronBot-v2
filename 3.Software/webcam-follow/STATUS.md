# Phase 1 - Status

| Item | Status | Notes |
|---|---|---|
| Controllers (body yaw, head pitch, presence) | **Verified** | Unit tests |
| Face detectors (YuNet, Haar) | **Verified** | They find drawn faces at three sizes, and nothing on an empty wall, on OpenCV 4.13 and 5.1 |
| Tracking between detections | **Verified** | CSRT, KCF and MIL (OpenCV 5.1 contrib, in the CI), and the template tracker (any OpenCV) |
| Reactive eyes on the display | **Verified** | Gaze, blinks, moods; `assets/eyes.jpg` is the neutral face |
| Closed loop with the emulator | **Verified** | In the CI's 14 s run (see the CI report) the face is found in every frame the person is in view, with no false faces and under 1 px median error, and the body settles within 2 deg of the person |
| SDK ctypes binding (`robot.py`) | **Verified** against a stand-in SDK | Floats, bool and RGB frame through the C interface; double buffering; clean shutdown. **Not run against the real DLL and robot** |
| Virtual-camera output | **Verified** with a stand-in `pyvirtualcam` | The OBS backend needs Windows and OBS |
| Model download (`models/fetch.py`) | **Verified** | Pinned to a commit, SHA-256 checked; the CI downloads it |
| End-to-end on the robot | **Pending hardware** | Needs the driver and a calibrated robot |

**Verified here:**
- the control laws;
- detection and tracking on synthetic frames;
- the whole app against an emulated robot and camera, including the SDK's double buffering;
- what the binding sends through the SDK's C interface.

**Needs the hardware:**
- loading the real DLL and connecting to the robot;
- a real camera and the OBS output;
- tuning `yaw_sign`, `pitch_sign`, `gaze_x_sign` and `cam`.

Use `--sim` and `--no-robot` first, then
[`../../6.Tests/bring-up/check_robot.py`](../../6.Tests/bring-up/check_robot.py) to validate the connection.
