"""Configuration for the face-tracking webcam app.

All tunable parameters live here. Adjust during first-run calibration
(especially `yaw_sign`, `pitch_sign` and `gaze_x_sign`, see README).
"""
from dataclasses import dataclass


@dataclass
class Config:
    # --- robot ---
    # Which robot: "usb" (the first on USB), "usb:VVVV:PPPP", or "loopback"
    # (a robot emulated inside the SDK). Empty: $ELECTRONBOT_ROBOT, or else "usb".
    robot: str = ""
    # The host SDK's library (electronbot.dll, libelectronbot.so) or its folder.
    # Empty: $ELECTRONBOT_SDK, or else the SDK's build folder
    # (../electronbot-sdk/build), or else the system's library path.
    sdk_library: str = ""

    # --- camera ---
    cam_index: int = 0          # robot's UVC camera (may not be 0; see README)
    camera_rotated_180: bool = True   # robot camera is mounted upside-down

    # --- face detection and tracking ---
    detector: str = "auto"      # auto | yunet | haar (auto: YuNet when its model is there)
    models_dir: str = ""        # another folder to look for the YuNet model in
    tracker: str = "auto"       # auto | csrt | kcf | mil | template | none
    detect_every: int = 5       # run the detector every N frames, track in between
    max_unconfirmed: int = 15   # frames a track may run without the detector seeing the face

    # --- control loop (horizontal axis -> body yaw, joint j6) ---
    kp: float = 6.0             # proportional gain (deg per normalized error tick)
    ema: float = 0.4            # error smoothing factor [0..1], higher = snappier
    deadzone: float = 0.06      # ignore error within +/- this fraction of half-width
    max_rate: float = 4.0       # max yaw change per tick (deg) -> rate limit
    yaw_limit: float = 85.0     # clamp (mechanical limit is +/- 90)
    yaw_sign: int = +1          # +1 or -1; determine on first run (see README)
    recenter_gain: float = 0.02 # how fast yaw returns to 0 when no face

    # --- attention (vertical position -> head pitch, joint j1) ---
    pitch_gain: float = 10.0    # head pitch (deg) for a face at the top or bottom edge
    pitch_limit: float = 12.0   # clamp (mechanical limit is +/- 15)
    pitch_ema: float = 0.15     # share of the remaining way the head moves per tick
    pitch_max_rate: float = 1.5 # max pitch change per tick (deg)
    pitch_sign: int = +1        # +1 or -1; determine on first run (see README)
    nod_depth: float = 4.0      # the nod when someone arrives (deg); 0 = no nod
    nod_ticks: int = 12         # how long the nod lasts (ticks)
    reacquire_s: float = 1.0    # a face after this long without one is someone arriving

    # --- display ---
    face_mode: str = "reactive" # reactive (eyes that follow and blink) | static (eyes_path)
    eyes_path: str = "assets/eyes.jpg"   # 240x240 image for the static mode
    gaze_x_sign: int = -1       # the display faces the person: the camera's right is its left
    blink_min_s: float = 2.5    # time between blinks, random in [min, max]
    blink_max_s: float = 6.0
    happy_s: float = 1.2        # the eyes smile this long when someone arrives
    sleepy_after_s: float = 15.0  # with nobody in view this long, the eyes get sleepy

    # --- output ---
    target_fps: int = 30
    vertical_recenter: bool = True       # digital vertical re-centering of the feed
