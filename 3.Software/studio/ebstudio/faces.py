"""The robot's face: two eyes on its round 240x240 display, drawn from numbers.

The style is that of the original project's expressions, designed by oooooohmygosh
(legacy/4.CAD-Model/Emoji): white shapes on black, two circles at rest. Here each eye is
a dozen numbers (Eye), so any expression turns into any other, and all of them can blink,
look somewhere and move a little by themselves.

    face = Face()
    face.show("happy", now)
    rgb = face.render(now)        # 240 x 240 x 3, uint8
"""

from __future__ import annotations

import math
import random
import re
from dataclasses import astuple, dataclass, replace

import numpy as np

SIZE = 240
HOME_X, HOME_Y = 49.0, 121.0      # the eyes' centres: this far from the middle, and this low
GAZE_X, GAZE_Y = 24.0, 18.0       # how far the eyes go when they look all the way
CHANGE = 0.32                     # seconds from one expression to the next
BLINK = 0.17                      # seconds, closing and opening
WHITE = (255.0, 255.0, 255.0)


@dataclass(frozen=True)
class Eye:
    """One eye, in pixels and degrees. As written here it is the left one of the image;
    pair() mirrors it for the right."""

    x: float = 0.0           # from its home, outwards is negative
    y: float = 0.0           # downwards
    w: float = 38.0          # half its width
    h: float = 38.0          # half its height
    oval: float = 1.0        # 1: an ellipse, 0: a box with round corners
    tilt: float = 0.0        # clockwise
    top: float = -20.0       # how much of its top is cut off; negative: nothing
    top_tilt: float = 0.0
    low: float = -20.0       # the same from below
    low_tilt: float = 0.0
    bow: float = 0.0         # how much the lower cut rises in the middle


def mirrored(eye: Eye) -> Eye:
    return replace(eye, x=-eye.x, tilt=-eye.tilt, top_tilt=-eye.top_tilt, low_tilt=-eye.low_tilt)


def pair(**numbers) -> tuple[Eye, Eye]:
    eye = Eye(**numbers)
    return eye, mirrored(eye)


@dataclass(frozen=True)
class Look:
    """An expression: the two eyes, their colour, and what else is on the display."""

    eyes: tuple[Eye, Eye]
    color: tuple[float, float, float] = WHITE
    heart: float = 0.0       # 1: the eyes are hearts
    extra: str = ""          # "tear", "dots", "zzz" or "spiral"
    blinks: bool = True
    gaze: float = 1.0        # how much the eyes follow what the robot looks at


LOOKS = {
    # After the original expressions.
    "neutral": Look(pair()),
    "excited": Look(pair(y=-8, h=34, low=17, bow=8), blinks=False, gaze=0.5),
    "sad": Look(pair(y=12, w=38, h=13, oval=0.0, tilt=-13), extra="tear", gaze=0.5),
    "angry": Look(pair(y=18, w=44, h=30, oval=0.15, top=25, top_tilt=27, low_tilt=5, low=3), blinks=False, gaze=0.4),
    "scared": Look(pair(y=-14, w=28, h=48, tilt=14), blinks=False, gaze=0.6),
    "disdain": Look((Eye(x=14, y=26, w=34, h=30, top=32, top_tilt=-7),
                     Eye(x=14, y=18, w=41, h=38, top=38, top_tilt=-9)), gaze=0.2),
    # More of them.
    "happy": Look(pair(y=4, h=36, low=40, bow=26), gaze=0.6),
    "surprised": Look(pair(y=-6, w=45, h=47), blinks=False),
    "sleepy": Look(pair(y=14, h=30, top=36), extra="zzz", blinks=False, gaze=0.2),
    "asleep": Look(pair(y=18, w=38, h=5, oval=0.0), extra="zzz", blinks=False, gaze=0.0),
    "love": Look(pair(w=42, h=40), color=(255.0, 84.0, 118.0), heart=1.0, blinks=False, gaze=0.5),
    "wink": Look((Eye(y=4, h=36, low=40, bow=26), Eye()), gaze=0.6),
    "curious": Look((Eye(y=6, w=32, h=30), Eye(y=-8, w=43, h=45))),
    "thinking": Look(pair(x=6, y=-26, w=30, h=29), extra="dots", gaze=0.2),
    "listening": Look(pair(y=-4, w=41, h=43)),
    "suspicious": Look(pair(y=4, w=42, h=30, top=20, top_tilt=6, low=16), gaze=1.0),
    "tired": Look(pair(y=12, h=32, top=30, top_tilt=-9), gaze=0.5),
    "dizzy": Look(pair(w=43, h=43), extra="spiral", blinks=False, gaze=0.0),
}
NAMES = tuple(LOOKS)


# ------------------------------------------------------------------ drawing

_Y, _X = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32)
_X += 0.5
_Y += 0.5


def _cover(distance: np.ndarray) -> np.ndarray:
    """How much of each pixel is inside, from the signed distance to the edge."""
    return np.clip(0.5 - distance, 0.0, 1.0)


def _corner(a: np.ndarray, b: np.ndarray, r: float) -> np.ndarray:
    """Inside both a and b, with the corner between them rounded by r."""
    u, v = np.maximum(a + r, 0.0), np.maximum(b + r, 0.0)
    return np.minimum(np.maximum(a, b), -r) + np.sqrt(u * u + v * v)


def eye_distance(eye: Eye, cx: float, cy: float, x: np.ndarray, y: np.ndarray, heart: float = 0.0) -> np.ndarray:
    """Signed distance (pixels, roughly) from each point to the eye's edge."""
    w, h = max(eye.w, 1.0), max(eye.h, 1.0)
    dx, dy = x - cx, y - cy
    a = math.radians(eye.tilt)
    px, py = dx * math.cos(a) + dy * math.sin(a), dy * math.cos(a) - dx * math.sin(a)
    r = min(w, h)
    qx, qy = np.abs(px) - (w - r), np.abs(py) - (h - r)
    d = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r
    if eye.oval > 0:
        k0 = np.hypot(px / w, py / h)
        k1 = np.maximum(np.hypot(px / (w * w), py / (h * h)), 1e-6)
        d = (1 - eye.oval) * d + eye.oval * np.maximum(k0 * (k0 - 1) / k1, -r)
    if heart > 0:
        d = (1 - heart) * d + heart * _heart(dx, dy, w)
    rounding = min(7.0, 0.35 * r)
    for cut, tilt, sign, bow in ((eye.top, eye.top_tilt, 1.0, 0.0), (eye.low, eye.low_tilt, -1.0, eye.bow)):
        if cut <= -10:
            continue
        a = math.radians(tilt)
        edge = -sign * (h - cut)               # the cut's height at the eye's centre
        if bow:
            edge = edge - bow * (1 - np.minimum((dx / w) ** 2, 1.5)) + bow
        line = (edge + dx * math.tan(a) - dy) * math.cos(a) * sign
        d = _corner(d, line, rounding)
    return d


def _heart(x: np.ndarray, y: np.ndarray, size: float) -> np.ndarray:
    """A heart `size` pixels to each side of (0, 0): two round lobes over a square corner."""
    s = size / 0.6036                       # the unit heart is this wide, from y = 0 (its tip) to 1.1
    px, py = np.abs(x) / s, 0.56 - y / s
    lobe = np.hypot(px - 0.25, py - 0.75) - math.sqrt(2) / 4
    along = 0.5 * np.maximum(px + py, 0)
    side = np.minimum(np.hypot(px, py - 1), np.hypot(px - along, py - along)) * np.sign(px - py)
    return s * np.where(px + py > 1, lobe, side)


def _segment(x, y, ax, ay, bx, by, r) -> np.ndarray:
    ux, uy = bx - ax, by - ay
    t = np.clip(((x - ax) * ux + (y - ay) * uy) / (ux * ux + uy * uy), 0, 1)
    return np.hypot(x - ax - t * ux, y - ay - t * uy) - r


class Canvas:
    """240x240 RGB, black, with shapes added in their colours."""

    def __init__(self):
        self.rgb = np.zeros((SIZE, SIZE, 3), np.float32)

    def shape(self, box, distance, color, opacity: float = 1.0) -> None:
        """Paint where distance(x, y) is negative, in the box (x0, y0, x1, y1)."""
        x0, y0 = (max(0, int(math.floor(v))) for v in box[:2])
        x1, y1 = (min(SIZE, int(math.ceil(v))) for v in box[2:])
        if x0 >= x1 or y0 >= y1 or opacity <= 0:
            return
        at = np.s_[y0:y1, x0:x1]
        a = (_cover(distance(_X[at], _Y[at])) * opacity)[..., None]
        self.rgb[at] += a * (np.asarray(color, np.float32) - self.rgb[at])

    def image(self) -> np.ndarray:
        return np.clip(self.rgb + 0.5, 0, 255).astype(np.uint8)


# -------------------------------------------------------------------- face


def color_of(text: str | None) -> tuple[float, float, float] | None:
    """The numbers of "#rrggbb"; None, which is each expression's own colour, stays None."""
    if text is None:
        return None
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(text)):
        raise ValueError(f"not a colour such as #ffaa00: {text!r}")
    return tuple(float(int(text[i:i + 2], 16)) for i in (1, 3, 5))


def _mix(a: Eye, b: Eye, u: float) -> Eye:
    return Eye(*(p + (q - p) * u for p, q in zip(astuple(a), astuple(b))))


def _ease(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


class Face:
    """The face over time. Give render() the time, in seconds, from any clock that only
    goes forwards."""

    def __init__(self, seed: int | None = None):
        self.rng = random.Random(seed)
        self.name = "neutral"
        self.since = -10.0
        self.before = LOOKS["neutral"].eyes, WHITE, 0.0     # what it was when it changed
        self.gaze = [0.0, 0.0]
        self.look_at = (0.0, 0.0)
        self.color = None                                   # None: each expression's own
        self.level = 0.0                                    # how loud it is speaking, 0 to 1
        self.next_blink = None
        self.blinked = -10.0
        self.last = None

    @classmethod
    def portrait(cls, name: str, color: str | None = None) -> np.ndarray:
        """An expression as a still image, some moments after it came."""
        face = cls(seed=0)
        face.color = color_of(color)
        face.next_blink = 100.0
        face.show(name, 0.0)
        return face.render(1.65)

    def show(self, name: str, now: float) -> None:
        """Change to another expression."""
        if name not in LOOKS:
            raise ValueError(f"unknown expression {name!r} (there are: {', '.join(NAMES)})")
        if name == self.name:
            return
        self.before = self._shape(now)
        self.name, self.since = name, now

    def look(self, x: float, y: float) -> None:
        """Where the eyes look: -1 to 1 each, from the display's left to its right, and
        from up to down."""
        self.look_at = (max(-1.0, min(1.0, float(x))), max(-1.0, min(1.0, float(y))))

    def blink(self, now: float) -> None:
        self.blinked = now

    # ----------------------------------------------------------------

    def _shape(self, now: float):
        """The eyes, their colour and how much of a heart they are, between expressions."""
        look = LOOKS[self.name]
        u = _ease((now - self.since) / CHANGE)
        eyes, color, heart = self.before
        return (tuple(_mix(a, b, u) for a, b in zip(eyes, look.eyes)),
                tuple(p + (q - p) * u for p, q in zip(color, look.color)),
                heart + (look.heart - heart) * u)

    def _open(self, now: float) -> float:
        """How open the eyes are: they blink, and close a little while they change."""
        look = LOOKS[self.name]
        if self.next_blink is None:
            self.next_blink = now + self.rng.uniform(1.5, 4.0)
        if now >= self.next_blink:
            if look.blinks:
                self.blinked = now
            # Once in a while, two in a row.
            self.next_blink = now + (0.28 if self.rng.random() < 0.15 else self.rng.uniform(2.4, 6.0))
        opening = 1.0
        phase = (now - self.blinked) / BLINK
        if 0 <= phase < 1:
            opening = 1 - math.sin(math.pi * phase)
        phase = (now - self.since) / CHANGE
        if 0 <= phase < 1:
            opening *= 1 - 0.55 * math.sin(math.pi * phase)
        return opening

    def _alive(self, now: float) -> tuple[float, float, float]:
        """What the expression does by itself: (dx, dy, scale of the height)."""
        t = now - self.since
        turn = 2 * math.pi * t
        if self.name in ("excited", "love"):
            return 0.0, -7 * abs(math.sin(turn * 1.1)), 1 + 0.05 * math.sin(turn * 2.2)
        if self.name == "happy":
            return 0.0, -2.5 * math.sin(turn * 0.7), 1.0
        if self.name == "scared":
            return 1.8 * math.sin(turn * 9), 1.0 * math.sin(turn * 7.3), 1 + 0.05 * math.sin(turn * 0.9)
        if self.name == "angry":
            return 0.0, 2.0 * math.sin(turn * 0.8), 1 + 0.10 * math.sin(turn * 0.8)
        if self.name in ("sad", "sleepy", "asleep", "tired"):
            return 0.0, 3.0 * math.sin(turn * 0.28), 1.0
        if self.name == "thinking":
            return 7 * math.sin(turn * 0.25), 0.0, 1.0
        if self.name == "dizzy":
            return 6 * math.sin(turn * 0.6), 4 * math.sin(turn * 1.2), 1.0
        return 0.0, 0.8 * math.sin(turn * 0.25), 1.0

    def render(self, now: float) -> np.ndarray:
        dt = 0.033 if self.last is None else max(0.0, min(0.2, now - self.last))
        self.last = now
        look = LOOKS[self.name]
        k = 1 - math.exp(-dt / 0.06)
        for i in (0, 1):
            self.gaze[i] += k * (self.look_at[i] * look.gaze - self.gaze[i])

        eyes, color, heart = self._shape(now)
        if self.color is not None and look.color == WHITE:
            color = self.color
        opening = self._open(now)
        dx, dy, stretch = self._alive(now)
        canvas = Canvas()
        for eye, side in zip(eyes, (-1, 1)):
            canvas.shape(*self._eye(eye, side, opening, dx, dy, stretch, heart), color)
        extra = getattr(self, f"_{look.extra}", None) if look.extra else None
        if extra is not None:
            centres = [(SIZE / 2 + side * HOME_X + eye.x + self.gaze[0] * GAZE_X + dx, HOME_Y + eye.y + self.gaze[1] * GAZE_Y + dy)
                       for eye, side in zip(eyes, (-1, 1))]
            extra(canvas, now - self.since, color, centres)
        return canvas.image()

    def _eye(self, eye: Eye, side: int, opening, dx, dy, stretch, heart):
        """(box, distance function) of one eye as it is now."""
        # The eye on the side it looks at is a little bigger, as if it were a ball's.
        near = 1 + 0.07 * self.gaze[0] * side
        loud = 1 + 0.16 * self.level
        h = eye.h * stretch * loud
        shut = max(0.0, min(1.0, opening))
        # A closed eye is a thin bar, as in the original expressions.
        now = replace(eye, w=eye.w * near + 3 * (1 - shut), h=max(3.2, h * near * shut),
                      oval=eye.oval * _ease(shut * 1.6),
                      top=eye.top * shut if eye.top > 0 else eye.top,
                      low=eye.low * shut if eye.low > 0 else eye.low, bow=eye.bow * shut)
        cx = SIZE / 2 + side * HOME_X + eye.x + self.gaze[0] * GAZE_X + dx
        cy = HOME_Y + eye.y + self.gaze[1] * GAZE_Y + dy
        reach = max(now.w, now.h) + 4
        return ((cx - reach, cy - reach, cx + reach, cy + reach),
                lambda x, y: eye_distance(now, cx, cy, x, y, heart * _ease(shut * 1.6)))

    # ------------------------------------------------- what else there is

    def _tear(self, canvas: Canvas, t: float, color, centres) -> None:
        """A tear runs down from the right eye every three seconds."""
        u = (t % 3.2) / 1.5
        if t < 0.8 or u >= 1:
            return
        x, y = SIZE / 2 + HOME_X + 22, HOME_Y + 34 + 62 * u * u
        r = 7.0 * min(1.0, 4 * u)

        def drop(px, py):
            up = np.clip((y - py) / (2.3 * r + 1e-6), 0, 1)
            return np.hypot(px - x, np.where(py > y, py - y, 0)) - r * (1 - up) * np.sqrt(1 + 1.2 * up)

        canvas.shape((x - r - 3, y - 3 * r - 3, x + r + 3, y + r + 3), drop, (120, 190, 255), min(1.0, 5 * (1 - u)))

    def _dots(self, canvas: Canvas, t: float, color, centres) -> None:
        """Three dots, one after another."""
        for i in range(3):
            up = max(0.0, math.sin(2 * math.pi * (t * 0.9 - i * 0.16)))
            x, y, r = SIZE / 2 + (i - 1) * 26, 184 - 9 * up, 6.0 + 1.5 * up
            canvas.shape((x - 10, y - 10, x + 10, y + 10), lambda px, py: np.hypot(px - x, py - y) - r,
                         color, min(1.0, t / 0.4) * (0.45 + 0.55 * up))

    def _spiral(self, canvas: Canvas, t: float, color, centres) -> None:
        """A black spiral turns in each eye, one the mirror of the other."""
        r, step, half = 37.0, 15.0, 3.3             # its size, from one turn to the next, and half its line
        for (cx, cy), side in zip(centres, (-1, 1)):
            def line(px, py):
                out = np.hypot(px - cx, py - cy)
                turns = out / step - side * np.arctan2(py - cy, px - cx) / math.tau - 1.1 * t
                return np.maximum(np.abs((turns % 1.0) - 0.5) * step - half, out - r)

            canvas.shape((cx - r, cy - r, cx + r, cy + r), line, (0, 0, 0), min(1.0, t / 0.35))

    def _zzz(self, canvas: Canvas, t: float, color, centres) -> None:
        """Three letters z float up to the right."""
        for i in range(3):
            u = (t * 0.33 - i / 3) % 1.0
            if t * 0.33 < i / 3:
                continue
            s = 4 + 6 * u
            x, y = SIZE / 2 + 24 + 62 * u + 4 * math.sin(6 * u), 90 - 66 * u

            def letter(px, py):
                bar = 1.4 + u
                return np.minimum(np.minimum(_segment(px, py, x - s, y - s, x + s, y - s, bar),
                                             _segment(px, py, x + s, y - s, x - s, y + s, bar)),
                                  _segment(px, py, x - s, y + s, x + s, y + s, bar))

            canvas.shape((x - s - 5, y - s - 5, x + s + 5, y + s + 5), letter, color,
                         min(1.0, 6 * u) * min(1.0, 3 * (1 - u)))
