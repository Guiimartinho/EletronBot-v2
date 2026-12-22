"""What the robot does by itself when it notices something: a hand in front of its chest, or
somebody who lifts it, shakes it and puts it down. The firmware says what happened
(../../electronbot-sdk/README.md); here is the answer.

The face always answers. The joints do when nobody else is using them, and not while the
robot is in somebody's hands, with fingers around its arms.
"""

from __future__ import annotations

import math
from typing import NamedTuple

from . import joints
from .moves import BUILT_IN, Move, load

HELD = "curious"            # the expression while somebody holds it


class Reflex(NamedTuple):
    face: str
    seconds: float                                  # how long the expression stays
    look: tuple[tuple[float, float], ...] = ()      # where the eyes go in that time, one place after another
    turn: dict[str, float] = {}                     # some joints go this far from where they are, and back
    move: Move | None = None                        # or one of the moves

    def answer(self, pose: dict[str, float]) -> Move | None:
        """What the joints do: from this pose, and back to it."""
        if self.move is not None:
            middle, end = self.move.keys[1:-1], self.move.duration
        elif self.turn:
            there = {name: joints.clamp_joint(name, pose[name] + by) for name, by in self.turn.items()}
            middle, end = [{"t": 0.35, "joints": there}, {"t": 0.95, "joints": there}], 1.4
        else:
            return None
        keys = [{"t": 0.0, "joints": dict(pose)}, *middle, {"t": end, "joints": dict(pose)}]
        return Move(keys, self.move.name if self.move else "reflex", self.move.title if self.move else "")


def _circle(way: int) -> tuple[tuple[float, float], ...]:
    """Once round the display, from the top."""
    return tuple((way * math.sin(math.tau * i / 12), -math.cos(math.tau * i / 12)) for i in range(13))


# For each thing it notices. Left and right are those of who stands in front of the robot, and
# so are the display's; the body turns that way with a positive angle, to the robot's right.
REFLEXES = {
    "up": Reflex("curious", 1.5, ((0, -1),), {"head": 12}),
    "down": Reflex("curious", 1.5, ((0, 1),), {"head": -12}),
    "left": Reflex("curious", 1.5, ((-1, 0),), {"body": 22}),
    "right": Reflex("curious", 1.5, ((1, 0),), {"body": -22}),
    "near": Reflex("surprised", 1.5, ((0, 0),), {"head": 7}),
    "away": Reflex("happy", 1.5, ((0, 0),)),
    "clockwise": Reflex("curious", 1.7, _circle(1)),
    "counterclockwise": Reflex("curious", 1.7, _circle(-1)),
    "wave": Reflex("happy", 3.3, ((0, 0),), move=load(BUILT_IN / "wave.json")),
    "picked_up": Reflex("surprised", 1.2, ((0, 0),)),
    "put_down": Reflex("happy", 2.2, ((0, 0),)),
    "shaken": Reflex("dizzy", 3.6),
}


def falling(accel: list[float]) -> tuple[float, float]:
    """Where the eyes go while somebody holds the robot: they slide to whichever side is lower,
    as if they were loose. `accel` is forwards, to its left (the display's right) and up, in g."""
    _, left, up = accel
    return joints.clamp(-1.6 * left, -1.0, 1.0), joints.clamp(up - 1.0, -1.0, 1.0)
