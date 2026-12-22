"""A drawn person to imitate, for the demonstration without a camera and for the tests,
which know its true angles. The pose network takes it for a real one."""

from __future__ import annotations

import math

import cv2
import numpy as np

SKIN, SHIRT, HAIR, WALL = (150, 180, 225), (150, 90, 50), (40, 50, 70), (196, 200, 204)
UPPER, FORE = 92, 78        # the arms' lengths, pixels

# Time: (left upper arm, left forearm, right upper arm, right forearm), in degrees from hanging,
# outwards. It waves with the left arm, then with the right one, and raises both.
SCRIPT = [
    (0.0, (8, 12, 8, 12)), (1.0, (8, 12, 8, 12)),
    (2.0, (95, 150, 8, 12)), (2.35, (95, 178, 8, 12)), (2.7, (95, 140, 8, 12)), (3.05, (95, 178, 8, 12)),
    (3.4, (95, 140, 8, 12)), (3.75, (95, 178, 8, 12)), (4.1, (95, 145, 8, 12)), (5.2, (8, 12, 8, 12)),
    (6.4, (85, 88, 85, 88)), (7.6, (150, 168, 150, 168)), (8.6, (150, 168, 150, 168)),
    (9.8, (85, 88, 20, 20)), (11.0, (20, 20, 85, 88)), (12.2, (8, 12, 95, 150)), (12.55, (8, 12, 95, 178)),
    (12.9, (8, 12, 95, 140)), (13.25, (8, 12, 95, 178)), (13.6, (8, 12, 95, 140)), (13.95, (8, 12, 95, 178)),
    (15.0, (8, 12, 8, 12)), (16.0, (8, 12, 8, 12)),
]
LENGTH = SCRIPT[-1][0]


def angles(t: float) -> tuple[float, ...]:
    """The arms at time t; it starts again at the end."""
    t %= LENGTH
    for (t0, a), (t1, b) in zip(SCRIPT, SCRIPT[1:]):
        if t <= t1:
            u = (t - t0) / (t1 - t0)
            u = u * u * (3 - 2 * u)
            return tuple(p + (q - p) * u for p, q in zip(a, b))
    return SCRIPT[-1][1]


def hand_height(upper: float, fore: float) -> float:
    """The angle from the shoulder to the wrist, from hanging."""
    a, b = math.radians(upper), math.radians(fore)
    return math.degrees(math.atan2(UPPER * math.sin(a) + FORE * math.sin(b), UPPER * math.cos(a) + FORE * math.cos(b)))


def draw(arms: tuple[float, ...], size: tuple[int, int] = (640, 480), smile: bool = False) -> np.ndarray:
    """A picture (BGR) of the person from the front. Their left is on the picture's right."""
    w, h = size
    k = h / 480
    image = np.full((h, w, 3), WALL, np.uint8)

    def at(x, y):
        return int(round((w / 2 + x * k) * 8)), int(round((h * 0.4 + y * k) * 8))

    def line(a, b, color, thick):
        cv2.line(image, at(*a), at(*b), color, max(1, int(thick * k)), cv2.LINE_AA, 3)

    def oval(center, axes, color, start=0, end=360, thick=-1):
        cv2.ellipse(image, at(*center), (int(axes[0] * k * 8), int(axes[1] * k * 8)), 0, start, end, color, thick, cv2.LINE_AA, 3)

    def shade(color, share):
        return tuple(min(255, int(v * share)) for v in color)

    body = [(-62, 0), (-30, -16), (30, -16), (62, 0), (56, 150), (52, 330), (-52, 330), (-56, 150)]
    cv2.fillPoly(image, [np.array([at(*p) for p in body], np.int32)], SHIRT, cv2.LINE_AA, 3)
    line((0, -14), (0, -34), shade(SKIN, 0.88), 34)
    oval((0, -78), (36, 47), SKIN)
    oval((0, -98), (38, 34), HAIR, 180, 360)
    for side in (-1, 1):
        oval((side * 36, -76), (6, 10), SKIN)
        oval((side * 14, -80), (7, 4), (255, 255, 255))
        oval((side * 14, -80), (3.4, 3.6), (60, 40, 30))
        line((side * 14 - 8, -91), (side * 14 + 8, -91), HAIR, 3)
    line((0, -78), (-3, -62), (110, 140, 190), 3)
    line((-3, -62), (4, -61), (110, 140, 190), 3)
    oval((0, -52), (15, 9) if smile else (12, 5), (90, 90, 180), 0, 180)
    for side, upper, fore in ((1, *arms[:2]), (-1, *arms[2:])):
        a, b = math.radians(upper), math.radians(fore)
        shoulder = side * 56, 14
        elbow = shoulder[0] + side * UPPER * math.sin(a), shoulder[1] + UPPER * math.cos(a)
        wrist = elbow[0] + side * FORE * math.sin(b), elbow[1] + FORE * math.cos(b)
        hand = wrist[0] + side * 20 * math.sin(b), wrist[1] + 20 * math.cos(b)
        for grow, share in ((5, 0.62), (0, 1.08)):
            line(shoulder, elbow, shade(SHIRT, share), 35 + grow)
            line(elbow, wrist, shade(SHIRT, share), 27 + grow)
        line(wrist, hand, shade(SKIN, 0.8), 25)
        line(wrist, hand, SKIN, 21)
        for finger in (-0.35, -0.12, 0.12, 0.35):
            line(hand, (hand[0] + side * 20 * math.sin(b + finger), hand[1] + 20 * math.cos(b + finger)), SKIN, 6)
    light = np.linspace(1.06, 0.86, h)[:, None, None]
    return np.clip(cv2.GaussianBlur(image, (5, 5), 0) * light, 0, 255).astype(np.uint8)


def frame(t: float) -> np.ndarray:
    """The demonstration at time t."""
    return draw(angles(t), smile=1.5 < t % LENGTH < 5)
