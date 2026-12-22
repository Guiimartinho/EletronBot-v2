"""From a person's pose to the robot's.

The robot has six joints, and a person many more, so this is a translation:

* the arms: how high the hand is becomes the arm's pitch, and how far out, its roll. With the
  hand up, the forearm's swing is the roll, so that a wave looks like one;
* the body turns with the shoulders and the face, and the head nods with the head.

The robot faces the person, and by default does as a mirror: raise your right hand, and the
arm on that side goes up, its left one. With mirror=False, its right one does.

Angles are the robot's, in degrees. Those of a person come from the points in metres
(pose.Person.world): x to the right of the image, y down, z away from the camera.
"""

from __future__ import annotations

import math
from collections import deque

import numpy as np

from .pose import (L_EAR, L_ELBOW, L_SHOULDER, L_WRIST, NOSE, R_EAR, R_ELBOW, R_SHOULDER, R_WRIST, Person)

SEEN = 0.4                  # a point less visible than this is not used
ARMS = {"left": (L_SHOULDER, L_ELBOW, L_WRIST, 1), "right": (R_SHOULDER, R_ELBOW, R_WRIST, -1)}
REST = {"head": 0.0, "left_roll": 0.0, "left_pitch": 0.0, "right_roll": 0.0, "right_pitch": 0.0, "body": 0.0}


def clamp(v: float, low: float, high: float) -> float:
    return max(low, min(high, v))


class OneEuro:
    """A filter that is slow with what trembles and quick with what moves (Casiez, Roussel
    and Vogel, 2012)."""

    def __init__(self, cutoff: float = 1.4, beta: float = 0.05):
        self.cutoff, self.beta = cutoff, beta
        self.t = self.x = None
        self.speed = 0.0

    @staticmethod
    def _share(cutoff: float, dt: float) -> float:
        r = 2 * math.pi * cutoff * dt
        return r / (r + 1)

    def __call__(self, t: float, x: float) -> float:
        if self.t is None or t - self.t > 1.0:
            self.t, self.x, self.speed = t, x, 0.0
            return x
        dt = max(t - self.t, 1e-3)
        self.speed += self._share(1.0, dt) * ((x - self.x) / dt - self.speed)
        self.x += self._share(self.cutoff + self.beta * abs(self.speed), dt) * (x - self.x)
        self.t = t
        return self.x


def from_down(v: np.ndarray) -> float:
    """The angle of a direction from hanging down: 0 down, 90 level, 180 up."""
    return math.degrees(math.acos(clamp(float(v[1]) / max(float(np.linalg.norm(v)), 1e-6), -1, 1)))


def forearm(person: Person, side: str) -> tuple[float, float] | None:
    """(how far up the forearm points, how far out from vertical it leans), in degrees; None
    when the elbow or the hand is not in the picture."""
    _, elbow, wrist, out = ARMS[side]
    if min(person.seen[elbow], person.seen[wrist]) < SEEN:
        return None
    v = person.world[wrist] - person.world[elbow]
    return from_down(v), math.degrees(math.atan2(out * float(v[0]), abs(float(v[1])) + 1e-6))


def arm(person: Person, side: str) -> tuple[float, float] | None:
    """(pitch, roll) for one of the person's arms, or None if it is not in the picture."""
    shoulder, elbow, wrist, out = ARMS[side]
    seen = person.seen
    if seen[shoulder] < SEEN or max(seen[elbow], seen[wrist]) < SEEN:
        return None
    v = person.world[wrist if seen[wrist] >= SEEN else elbow] - person.world[shoulder]
    height = from_down(v)
    outwards = out * float(v[0]) / max(float(np.linalg.norm(v)), 1e-6)
    if height < 45 and v[2] > 0.10:             # behind the back
        return -clamp(0.6 * height, 0, 20), 0.0
    # An arm at rest hangs some ten degrees out.
    pitch, roll = (height - 12) * 1.07, 30 * clamp((outwards - 0.25) / 0.65, 0, 1)
    fore = forearm(person, side)
    if fore is not None:
        up, lean = fore
        # The more the hand is up, the more the forearm decides.
        share = clamp((up - 100) / 30, 0, 1) * clamp((height - 50) / 20, 0, 1)
        pitch += share * ((height + up) / 2 * 1.06 - pitch)
        roll += share * (clamp(12 + 0.45 * lean, 12, 30) - roll)
    return clamp(pitch, 0, 180), roll


def turned(person: Person) -> float:
    """How far the person has turned to their own left, in degrees: the shoulders, and the
    face, which people turn more."""
    w, seen = person.world, person.seen
    angle = 0.0
    if min(seen[L_SHOULDER], seen[R_SHOULDER]) >= SEEN:
        d = w[L_SHOULDER] - w[R_SHOULDER]
        angle += 0.6 * math.degrees(math.atan2(float(d[2]), max(float(d[0]), 0.05)))
    if seen[NOSE] >= SEEN:
        d = w[NOSE] - (w[L_EAR] + w[R_EAR]) / 2
        angle += 0.7 * math.degrees(math.atan2(float(d[0]), max(-float(d[2]), 0.03)))
    return angle


def nod(person: Person) -> float | None:
    """How far up the face points, in degrees, as far as the points say: each person, and
    each camera, has another angle for straight ahead."""
    if person.seen[NOSE] < SEEN:
        return None
    d = person.world[NOSE] - (person.world[L_EAR] + person.world[R_EAR]) / 2
    return math.degrees(math.atan2(-float(d[1]), max(float(np.hypot(d[0], d[2])), 0.02)))


class Waves:
    """Tells when the person waves: the hand is up and the forearm goes to and fro."""

    SWING, TIMES, WITHIN, AGAIN = 11.0, 3, 2.2, 4.0
    UP, GAP = 110.0, 0.5            # degrees; seconds that the hand may be lost or down

    def __init__(self):
        self.last: dict[str, tuple[float, int]] = {}    # side: (the farthest angle, which way it goes)
        self.seen = dict.fromkeys(ARMS, -10.0)
        self.turns: dict[str, deque] = {side: deque() for side in ARMS}
        self.quiet_until = -1.0

    def __call__(self, person: Person, t: float) -> bool:
        waved = False
        for side in ARMS:
            fore, turns = forearm(person, side), self.turns[side]
            if fore is None or fore[0] < self.UP:
                if t - self.seen[side] > self.GAP:
                    self.last.pop(side, None)
                    turns.clear()
                continue
            self.seen[side], angle = t, fore[1]
            far, way = self.last.get(side, (angle, 0))
            if way == 0 and abs(angle - far) > self.SWING:
                way, far = (1 if angle > far else -1), angle
            elif way and (angle - far) * way > 0:
                far = angle
            elif way and (far - angle) * way > self.SWING:
                turns.append(t)
                way, far = -way, angle
            self.last[side] = far, way
            while turns and t - turns[0] > self.WITHIN:
                turns.popleft()
            if len(turns) >= self.TIMES and t >= self.quiet_until:
                waved = True
                turns.clear()
        if waved:
            self.quiet_until = t + self.AGAIN
        return waved


class Imitator:
    """The robot's pose for each picture of the person."""

    def __init__(self, mirror: bool = True):
        self.mirror = mirror
        self.filters = {joint: OneEuro() for joint in REST}
        self.ahead: float | None = None         # the nod of somebody looking straight ahead
        self.last: float | None = None
        self.waves = Waves()
        self.waved = False

    def __call__(self, person: Person, t: float) -> dict[str, float]:
        goal = dict(REST)
        for side in ARMS:
            got = arm(person, side)
            other = {"left": "right", "right": "left"}[side] if self.mirror else side
            if got is not None:
                goal[f"{other}_pitch"], goal[f"{other}_roll"] = got
        # A positive body angle is to the robot's right: the person's left, as a mirror.
        goal["body"] = clamp(turned(person) * (1 if self.mirror else -1), -80, 80)
        face = nod(person)
        if face is not None:
            dt = 0.0 if self.last is None else min(t - self.last, 0.2)
            if self.ahead is None:
                self.ahead = face
            # It gets used to somebody who looks down at the screen, in half a minute.
            self.ahead += (face - self.ahead) * dt / 30
            goal["head"] = clamp((face - self.ahead) * 0.8, -15, 15)
        self.last = t
        self.waved = self.waves(person, t)
        return {joint: self.filters[joint](t, angle) for joint, angle in goal.items()}
