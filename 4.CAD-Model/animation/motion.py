"""The robot's joints, and what happens when in the animation.

Frame: that of the author's CAD assembly, in millimetres. The robot faces -Y, its
own left is +X and up is +Z. Angles are the firmware's model angles, in degrees
(joint table: 3.Software/electronbot-sdk/README.md).

The joint axes are the author's: the pivots of the robot in Electron Studio
(legacy/3.Software/Unity/ElectronBot-Studio/Assets/Prefabs/ElectronBot.prefab),
moved to this frame. The CAD parts agree with them: the shoulder's bearing, gear and
push-rod screw are centred on the shoulder axis within 0.02 mm, and the neck axis is
the neck servo's.

numpy only: render.py draws what this module says, and tests/ check it.
"""

from __future__ import annotations

import math
from typing import NamedTuple

import numpy as np

# ------------------------------------------------------------------- joints

# j1 to j6 in the firmware's order, with the range it accepts for each.
LIMITS = {
    "head": (-15.0, 15.0),
    "left_roll": (0.0, 30.0),
    "left_pitch": (-20.0, 180.0),
    "right_roll": (0.0, 30.0),
    "right_pitch": (-20.0, 180.0),
    "body": (-90.0, 90.0),
}

# With an arm raised above this pitch, less roll than this and the CAD model's arm
# shell reaches the head's (by up to 2.4 mm at 180 degrees of pitch and no roll).
RAISED_PITCH = 130.0
RAISED_MIN_ROLL = 15.0


class Pose(NamedTuple):
    head: float = 0.0
    left_roll: float = 0.0
    left_pitch: float = 0.0
    right_roll: float = 0.0
    right_pitch: float = 0.0
    body: float = 0.0


WAIST = np.array([0.0, 3.0, 0.0])            # axis Z: the waist bearing
NECK = np.array([0.0, -5.2, 32.5])           # axis X
SHOULDER = np.array([19.76, 1.71, 3.75])     # the left one; its axis is A
TILT = math.radians(15.0)                    # of the shoulder axes, outer end up

# The left shoulder's frame: A along the axis, outwards; Y; C across, upwards.
A = np.array([math.cos(TILT), 0.0, math.sin(TILT)])
Y = np.array([0.0, 1.0, 0.0])
C = np.array([-math.sin(TILT), 0.0, math.cos(TILT)])

# In that frame, from SHOULDER:
HINGE = (7.0, 4.0)            # (a, c): the arm shell swings on it for the roll
PIN = (7.0, 0.0)              # (a, c): where the push-rod screw pushes the shell
GEAR_16 = (-9.85, -10.01)     # (y, c): the pitch servo's gear, meshed with the 12-tooth one
LEVER = (-9.96, 10.41)        # (a, y): the roll servo's shaft; its lever pushes the screw

MIRROR = np.diag([-1.0, 1.0, 1.0, 1.0])      # the right arm is the left one mirrored


def rotation(axis, degrees: float, point) -> np.ndarray:
    """4x4 matrix of a right-handed turn about `axis` through `point`."""
    x, y, z = np.asarray(axis, float) / np.linalg.norm(axis)
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    r = np.array([[c + x * x * (1 - c), x * y * (1 - c) - z * s, x * z * (1 - c) + y * s],
                  [y * x * (1 - c) + z * s, c + y * y * (1 - c), y * z * (1 - c) - x * s],
                  [z * x * (1 - c) - y * s, z * y * (1 - c) + x * s, c + z * z * (1 - c)]])
    m = np.eye(4)
    m[:3, :3] = r
    p = np.asarray(point, float)
    m[:3, 3] = p - r @ p
    return m


def translation(v) -> np.ndarray:
    m = np.eye(4)
    m[:3, 3] = v
    return m


def push_rod_travel(roll: float) -> float:
    """How far the push-rod screw moves along the shoulder axis (mm)."""
    return (HINGE[1] - PIN[1]) * math.sin(math.radians(roll))


def lever_angle(roll: float) -> float:
    """How far the roll servo turns its lever for that (degrees)."""
    return math.degrees(math.asin(push_rod_travel(roll) / LEVER[1]))


def left_arm(roll: float, pitch: float) -> dict[str, np.ndarray]:
    """The left shoulder's moving parts, from the body's frame."""
    hinge = SHOULDER + HINGE[0] * A + HINGE[1] * C
    gear = SHOULDER + GEAR_16[0] * Y + GEAR_16[1] * C
    lever = SHOULDER + LEVER[0] * A + LEVER[1] * Y
    shoulder = rotation(A, -pitch, SHOULDER)          # positive pitch: the arm comes forward
    return {
        "shoulder": shoulder,
        "arm": shoulder @ rotation(Y, -roll, hinge),  # positive roll: the arm opens
        "rod": shoulder @ translation(push_rod_travel(roll) * A),
        "gear16": rotation(A, pitch * 12 / 16, gear),
        "lever": rotation(C, lever_angle(roll), lever),
    }


def links(pose: Pose) -> dict[str, np.ndarray]:
    """Where each rigid group of parts is: matrices from its place in the CAD
    assembly (all joints at zero) to its place in `pose`."""
    body = rotation((0, 0, 1), -pose.body, WAIST)
    m = {
        "base": np.eye(4),
        "body": body,
        "head": body @ rotation((1, 0, 0), -pose.head, NECK),   # positive: looks up
    }
    for name, link in left_arm(pose.left_roll, pose.left_pitch).items():
        m[f"left_{name}"] = body @ link
    for name, link in left_arm(pose.right_roll, pose.right_pitch).items():
        m[f"right_{name}"] = body @ MIRROR @ link @ MIRROR
    return m


# ----------------------------------------------------------------- timeline
#
# The film opens with the finished robot, which comes apart (INTRO), then:
# the assembly, from INTRO on, and the movements, MOVES seconds later, for END seconds.
# It ends as it opened, so that it loops. The functions take the time from the start of
# the film; the tables below count from the start of the assembly, or of the movements.

INTRO = 1.5
MOVES = 16.1
END = 16.4


def duration() -> float:
    return INTRO + MOVES + END


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


# ----------------------------------------------------------------- assembly

FLIGHT = 0.75        # seconds a part takes to its place
HOLD = 0.75          # a servo waits this long outside while its ServoDrive goes in


class Part(NamedTuple):
    name: str
    start: float                             # when it appears, seconds
    come: tuple[float, float, float]         # where from, relative to its place, mm
    link: str = "body"                       # what it moves with
    both: bool = False                       # a left-side part, with its mirror on the right
    hold: float = 0.0                        # how long it waits there before it comes
    dock: tuple[float, float, float] | None = None   # comes to a waiting part from here
    turned: tuple[float, float, float] | None = None  # waits turned about a vertical through here


def servo(name: str, start: float, come, back, **kw) -> list[Part]:
    """A servo and its ServoDrive, which goes in at the servo's back (the unit vector
    `back` points out of it)."""
    dock = tuple(15.0 * float(x) for x in back)
    return [Part(f"{name}-servo", start, come, hold=HOLD, **kw),
            Part(f"{name}-drive", start, come, hold=HOLD, dock=dock, **kw)]


PARTS = [
    Part("base-bottom", 0.10, (0, 0, 45), "base"),
    Part("base-board", 0.50, (0, 45, 10), "base"),
    Part("base-top", 1.15, (0, 0, 55), "base"),
    Part("waist-bearing", 1.55, (0, 0, 60), "base"),
    *servo("waist", 1.80, (0, 0, 50), (0, 0, 1)),

    *servo("pitch", 3.40, (42, -18, 6), -A, both=True),
    *servo("roll", 3.60, (38, 30, 22), -C, both=True),
    Part("gear-16t", 4.85, (35, 0, 0), "gear16", both=True),
    Part("lever", 5.00, (0, 10, 40), "lever", both=True),
    Part("gear-12t", 5.20, (40, 0, 10), "shoulder", both=True),
    Part("shoulder-bearing", 5.35, (45, 0, 12), both=True),
    Part("shoulder-shaft", 5.50, (50, 0, 13), "shoulder", both=True),
    Part("screw", 5.65, (60, 0, 16), "rod", both=True),
    Part("stop", 5.65, (60, 0, 16), "rod", both=True),

    Part("sensor-board", 6.60, (0, -50, 0), hold=0.6),
    Part("camera", 7.30, (0, -60, 10)),

    Part("neck", 8.40, (0, 0, 50)),
    Part("body-rear-left", 8.60, (18, 45, 0)),
    Part("body-rear-right", 8.60, (-18, 45, 0)),
    Part("body-front", 9.00, (0, -55, 0)),

    *servo("neck", 9.90, (0, 0, 34), (1, 0, 0), link="head"),
    # It waits with its component side to the camera, then turns the display forwards.
    Part("head-board", 10.60, (0, -45, 0), "head", hold=1.2, turned=(0.0, -18.6, 42.0)),
    Part("board-holder", 12.20, (0, -35, -10), "head"),
    Part("head-rear", 12.50, (0, 50, 10), "head"),
    Part("head-front", 12.80, (0, -45, 25), "head"),
    Part("glass", 13.20, (0, -45, 0), "head"),

    Part("pin", 14.00, (30, 0, 8), "arm", both=True),
    Part("arm-inner", 14.10, (40, 0, 0), "arm", both=True),
    Part("arm-outer", 14.40, (50, 0, 0), "arm", both=True),
]

POWER_ON = 15.35     # the display lights up
APART = (0.6, 1.3)   # while the robot comes apart, from the start of the film


def ease_out(u: float) -> float:
    return 1 - (1 - u) ** 3


def arrival(part: Part, t: float) -> tuple[np.ndarray, float]:
    """(4x4 matrix from its place, opacity) of a part at time t."""
    if t < INTRO:
        u = clamp((t - APART[0]) / (APART[1] - APART[0]))
        return translation(np.asarray(part.come, float) * u ** 3), clamp((1 - u) / 0.5)

    t -= INTRO

    def left(start, seconds):       # what is left of a move: 1 before it, 0 after
        return 1 - ease_out(clamp((t - start) / seconds))

    way = left(part.start + part.hold, FLIGHT)
    offset = np.asarray(part.come, float) * way
    if part.dock is not None:
        offset = offset + np.asarray(part.dock) * left(part.start + 0.2, part.hold - 0.2)
    m = translation(offset)
    if part.turned is not None:
        m = m @ rotation((0, 0, 1), 180 * way, part.turned)
    return m, clamp((t - part.start) / 0.25)


# --------------------------------------------------------------- movements

# Each joint's keyframes, in seconds from the start of the movements; between two, it eases
# from one to the other. Every value stays in LIMITS, and an arm raised above
# RAISED_PITCH stays opened by RAISED_MIN_ROLL or more.
TRACKS = {
    "body": [(0.2, 0), (1.0, 90), (1.3, 90), (2.6, -90), (2.9, -90), (3.6, 0),
             (12.6, 0), (13.2, -25), (13.9, 25), (14.6, -20), (15.2, 0)],
    "head": [(3.8, 0), (4.3, 15), (4.6, 15), (5.2, -15), (5.5, -15), (5.9, 0),
             (12.6, 0), (13.0, 10), (13.5, -6), (14.0, 10), (14.5, -6), (15.0, 0)],
    "left_roll": [(6.1, 0), (6.6, 30), (7.0, 0), (7.5, 30), (8.0, 0),
                  (8.4, 0), (8.9, 25), (11.4, 25), (12.2, 0),
                  (12.6, 0), (13.0, 12), (14.8, 12), (15.2, 0)],
    "right_roll": [(6.1, 0), (6.6, 30), (7.0, 0), (7.5, 30), (8.0, 0),
                   (8.4, 0), (8.9, 25), (11.4, 25), (12.2, 0),
                   (12.6, 0), (13.0, 24), (13.3, 30), (13.6, 16), (13.9, 30), (14.2, 16),
                   (14.5, 30), (14.8, 16), (15.2, 0)],
    "left_pitch": [(8.0, 0), (8.5, -20), (8.7, -20), (10.0, 180), (10.5, 180), (12.2, 0),
                   (12.6, 0), (13.0, 35), (13.6, -15), (14.2, 35), (14.8, -15), (15.2, 0)],
    "right_pitch": [(8.0, 0), (8.5, -20), (8.7, -20), (10.0, 180), (10.5, 180), (12.2, 0),
                    (12.6, 0), (13.2, 165), (14.6, 165), (15.2, 0)],
}
X_RAY = (8.3, 12.3)             # the body shells are ghosted: the gears raise the arms
HAPPY = (12.8, 15.3)            # the eyes smile
BLINKS = (3.0, 7.7, 12.45, 15.6)


def track(keys, t: float) -> float:
    if t <= keys[0][0]:
        return float(keys[0][1])
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t < t1:
            u = (t - t0) / (t1 - t0)
            return v0 + (v1 - v0) * (0.5 - 0.5 * math.cos(math.pi * u))
    return float(keys[-1][1])


def pose(t: float) -> Pose:
    """The joints' angles at time t."""
    return Pose(**{joint: track(keys, t - INTRO - MOVES) for joint, keys in TRACKS.items()})


def shell_opacity(t: float) -> float:
    """Of the body shells."""
    ghost, fade = 0.18, 0.4
    m = t - INTRO - MOVES
    return 1 - (1 - ghost) * clamp(min((m - X_RAY[0]) / fade, (X_RAY[1] - m) / fade))


def face(t: float) -> dict | None:
    """The eyes on the display (arguments of 3.Software/webcam-follow's draw_eyes),
    or None while it is off."""
    lit = INTRO + POWER_ON
    if t < INTRO:                                       # on until the robot comes apart
        return {"openness": 1.0} if t < APART[0] else None
    if t < lit:
        return None
    openness = clamp((t - lit) / 0.35)
    m = t - INTRO - MOVES
    for b in BLINKS:
        openness = min(openness, abs(m - b) / 0.09)
    # The eyes lead the head: they look where the body turns to, up when it looks up.
    p, ahead = pose(t), pose(t + 0.25)
    return {"gaze": (-clamp((ahead.body - p.body) / 25, -1), -clamp((ahead.head - p.head) / 6, -1)),
            "openness": clamp(openness),
            "mood": "happy" if HAPPY[0] < m < HAPPY[1] else "neutral"}


# ------------------------------------------------------- camera and captions


def camera(t: float) -> tuple[float, float, float]:
    """(azimuth, elevation) in degrees and the height it looks at (mm). Azimuth 0 is in
    front of the robot, positive towards its left."""
    rest, m = (10.0, 12.0, 4.0), INTRO + MOVES
    keys = [(0.5, rest), (INTRO, (-52.0, 24.0, -14.0)), (INTRO + 6.4, (-22.0, 20.0, -3.0)),
            (INTRO + 10.4, (6.0, 17.0, 1.0)), (INTRO + 15.3, (30.0, 16.0, 4.0)),
            (m + 0.6, (14.0, 14.0, 4.0)), (m + 6.0, (14.0, 14.0, 4.0)),
            (m + 8.4, (30.0, 13.0, 5.0)), (m + 12.0, (30.0, 13.0, 5.0)), (m + 13.0, rest)]
    return tuple(track([(k, v[i]) for k, v in keys], t) for i in range(3))


# (start, end, title, line below), in seconds from the start of the film.
CAPTIONS = [
    (0.0, INTRO - 0.2, "ElectronBot", "assembly and movements"),
    (INTRO + 0.10, INTRO + 3.35, "Base", "USB-C board, waist bearing, servo with its ServoDrive board"),
    (INTRO + 3.35, INTRO + 6.50, "Shoulders", "two servos each: gears raise the arm, a push rod opens it"),
    (INTRO + 6.50, INTRO + 8.35, "Body electronics", "sensor board (USB hub, IMU, gestures) and camera"),
    (INTRO + 8.35, INTRO + 9.85, "Body", "neck and shells"),
    (INTRO + 9.85, INTRO + 13.95, "Head", "neck servo, control board with the round LCD, shells, glass"),
    (INTRO + 13.95, INTRO + 15.25, "Arms", "shells on the shoulder shafts"),
    (INTRO + 15.25, INTRO + MOVES + 0.1, "Power on", "the eyes of the webcam app"),
    (INTRO + MOVES + 0.1, INTRO + MOVES + 3.7, "Body", "j6: -90° to 90°"),
    (INTRO + MOVES + 3.7, INTRO + MOVES + 6.0, "Head", "j1: -15° to 15°"),
    (INTRO + MOVES + 6.0, INTRO + MOVES + 8.1, "Arms out", "j2, j4: 0° to 30°"),
    (INTRO + MOVES + 8.1, INTRO + MOVES + 12.4, "Arms up", "j3, j5: -20° to 180°"),
    (INTRO + MOVES + 12.4, INTRO + MOVES + 15.3, "All six joints", "together"),
    (INTRO + MOVES + 15.4, INTRO + MOVES + END, "ElectronBot", "assembly and movements"),
]


def caption(t: float) -> tuple[str, str, float] | None:
    """(title, line below, opacity). The first one is there from the start and the last one
    to the end, for the loop."""
    for start, end, title, below in CAPTIONS:
        if start <= t < end:
            fade_in = 1.0 if start == 0 else (t - start) / 0.2
            fade_out = 1.0 if end >= duration() else (end - t) / 0.2
            return title, below, clamp(min(fade_in, fade_out))
    return None
