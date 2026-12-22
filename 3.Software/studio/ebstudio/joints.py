"""The robot's six joints: their names and ranges, and how to move them without harm.

The names and the ranges are the firmware's (joint table: ../../electronbot-sdk/README.md),
in degrees. Left and right are the robot's own.

Two rules keep a movement safe, whatever asks for it:

* A joint has a top speed, and gets there and stops gently.
* An arm raised beside the head stays open. In the CAD model, a closed arm reaches the
  head above about 135 degrees of pitch (clearance table: 4.CAD-Model/STATUS.md). So the
  arm opens before it goes up there, and closes only after it is down.
"""

from __future__ import annotations

import math

NAMES = ("head", "left_roll", "left_pitch", "right_roll", "right_pitch", "body")    # j1 to j6
LIMITS = {
    "head": (-15.0, 15.0),
    "left_roll": (0.0, 30.0),
    "left_pitch": (-20.0, 180.0),
    "right_roll": (0.0, 30.0),
    "right_pitch": (-20.0, 180.0),
    "body": (-90.0, 90.0),
}
# Top speeds, in degrees per second: a cautious choice, to be tuned on the robot.
SPEED = {"head": 110.0, "left_roll": 130.0, "left_pitch": 380.0,
         "right_roll": 130.0, "right_pitch": 380.0, "body": 220.0}
RAMP = 0.16         # seconds from rest to the top speed

# The arm opens from 0 to OPEN degrees of roll while its pitch goes from RAISING to RAISED.
RAISING, RAISED, OPEN = 125.0, 135.0, 15.0
ARMS = (("left_roll", "left_pitch"), ("right_roll", "right_pitch"))


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def clamp_joint(name: str, angle: float) -> float:
    """`angle` in the joint's range. The firmware ignores a set-point outside it."""
    angle = float(angle)
    if not math.isfinite(angle):
        raise ValueError(f"{name}: not a number of degrees: {angle}")
    return clamp(angle, *LIMITS[name])


def min_roll(pitch: float) -> float:
    """How open an arm has to be at this pitch."""
    return OPEN * clamp((pitch - RAISING) / (RAISED - RAISING), 0.0, 1.0)


def max_pitch(roll: float) -> float:
    """How high an arm this open can go."""
    return LIMITS["left_pitch"][1] if roll >= OPEN else RAISING + (RAISED - RAISING) * max(roll, 0.0) / OPEN


def safe(pose: dict[str, float]) -> dict[str, float]:
    """The pose in the joints' ranges, with a raised arm open."""
    out = {name: clamp_joint(name, pose.get(name, 0.0)) for name in NAMES}
    for roll, pitch in ARMS:
        out[roll] = max(out[roll], min_roll(out[pitch]))
    return out


class Mover:
    """Takes the joints to their targets, one step at a time.

    `at` is where they are told to be: what the robot gets. step() moves it towards the
    target within the speeds and the rule for raised arms. With `follow`, the target moves
    by itself (a move being played): the joints keep up with it at up to their top speed,
    with no ramps, which would only make them late.
    """

    def __init__(self, at: dict[str, float] | None = None):
        self.at = safe(at or {})
        self.velocity = dict.fromkeys(NAMES, 0.0)

    def jump(self, pose: dict[str, float]) -> None:
        """Take this as where the joints are, as when somebody moved them by hand."""
        for name in NAMES:
            if name in pose:
                self.at[name] = clamp_joint(name, pose[name])
        self.velocity = dict.fromkeys(NAMES, 0.0)

    def step(self, target: dict[str, float], dt: float, follow: bool = False) -> dict[str, float]:
        goal = {name: clamp_joint(name, target.get(name, self.at[name])) for name in NAMES}
        for roll, pitch in ARMS:
            goal[roll] = max(goal[roll], min_roll(max(goal[pitch], self.at[pitch])))
            goal[pitch] = min(goal[pitch], max_pitch(self.at[roll]))
        for name in NAMES:
            top = SPEED[name]
            error = goal[name] - self.at[name]
            if follow:
                move = clamp(error, -top * dt, top * dt)
                self.velocity[name] = move / dt if dt > 0 else 0.0
            else:
                rate = top / RAMP
                # The fastest speed from which it can still stop on the target.
                wanted = math.copysign(min(top, math.sqrt(2 * rate * abs(error))), error)
                v = self.velocity[name]
                v += clamp(wanted - v, -rate * dt, rate * dt)
                move = v * dt
                if abs(move) >= abs(error) and move * error >= 0:
                    move, v = error, 0.0
                self.velocity[name] = v
            self.at[name] = clamp_joint(name, self.at[name] + move)
        for roll, pitch in ARMS:
            self.at[roll] = max(self.at[roll], min_roll(self.at[pitch]))
        return dict(self.at)

    def still(self, target: dict[str, float], tolerance: float = 0.05) -> bool:
        """Whether the joints have arrived (a raised arm stays open, whatever it was asked)."""
        goal = safe({**self.at, **target})
        return all(abs(goal[n] - self.at[n]) <= tolerance for n in NAMES)
