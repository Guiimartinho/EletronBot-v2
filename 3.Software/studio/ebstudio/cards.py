"""Cards for the round display: an icon, a few words and a line below, for a few seconds.

    card(text="14:30", title="Team meeting", icon="calendar", color="#5fd7ff")
"""

from __future__ import annotations

import functools
import math
import unicodedata

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SIZE = 240
FINE = 4            # the icons are drawn this many times larger, and reduced
# Fonts with accents that Windows and Linux usually have. Pillow's own has none.
FONTS = ("segoeuisb.ttf", "seguisb.ttf", "segoeui.ttf", "DejaVuSans-Bold.ttf", "NotoSans-Bold.ttf", "LiberationSans-Bold.ttf",
         "Ubuntu-B.ttf", "Arial.ttf")
FADE = 0.18         # seconds to appear


@functools.lru_cache(maxsize=1)
def font_file() -> str | None:
    for name in FONTS:
        try:
            ImageFont.truetype(name, 20)
            return name
        except OSError:
            continue
    return None


@functools.lru_cache(maxsize=64)
def font(size: int):
    name = font_file()
    return ImageFont.truetype(name, size) if name else ImageFont.load_default(size)


def writable(text: str) -> str:
    """The text as the font can write it: without accents if it has none."""
    text = " ".join(str(text).split())
    if font_file() is not None:
        return text
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def width_at(y: float) -> float:
    """How wide the round display is at a height, with a margin."""
    d = SIZE / 2 - 14
    return 2 * math.sqrt(max(d * d - (y - SIZE / 2) ** 2, 0))


def wrap(text: str, face, width: float) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        longer = f"{line} {word}".strip()
        if line and face.getlength(longer) > width:
            lines.append(line)
            line = word
        else:
            line = longer
    return [*lines, line] if line else lines


def fit(text: str, top: float, bottom: float, largest: int) -> tuple[list[str], int]:
    """(the text's lines, their size), as large as fits between two heights."""
    for size in range(largest, 16, -2):
        face, step = font(size), size * 1.12
        for n in range(1, 6 if size < 24 else 4):
            if n * step > bottom - top + size * 0.2:
                break
            y0 = (top + bottom) / 2 - n * step / 2
            width = min(width_at(y0), width_at(y0 + n * step))
            lines = wrap(text, face, width)
            if len(lines) <= n and all(face.getlength(line) <= width for line in lines):
                return lines, size
    face, width = font(18), width_at(top)               # too long: what fits, and an ellipsis
    lines = wrap(text, face, width)[:max(1, int((bottom - top) / 20))]
    while lines and face.getlength(lines[-1] + "…") > width and len(lines[-1]) > 1:
        lines[-1] = lines[-1][:-1]
    return [*lines[:-1], lines[-1] + "…"] if lines else [], 18


# ------------------------------------------------------------------ icons
# Each draws in a square from -1 to 1, with y downwards.


class Pen:
    def __init__(self, draw: ImageDraw.ImageDraw, x: float, y: float, r: float, color):
        self.draw, self.x, self.y, self.r, self.color = draw, x, y, r, color

    def at(self, x: float, y: float) -> tuple[float, float]:
        return self.x + x * self.r, self.y + y * self.r

    def line(self, *points, width: float = 0.17) -> None:
        points, w = [self.at(*p) for p in points], width * self.r
        self.draw.line(points, fill=self.color, width=round(w), joint="curve")
        for x, y in points:
            self.draw.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=self.color)

    def disc(self, x: float, y: float, r: float, color=None) -> None:
        (x0, y0), (x1, y1) = self.at(x - r, y - r), self.at(x + r, y + r)
        self.draw.ellipse((x0, y0, x1, y1), fill=color or self.color)

    def ring(self, r: float, width: float = 0.17) -> None:
        (x0, y0), (x1, y1) = self.at(-r, -r), self.at(r, r)
        self.draw.ellipse((x0, y0, x1, y1), outline=self.color, width=round(width * self.r))

    def box(self, x0, y0, x1, y1, r=0.16, fill=None, width: float = 0.17) -> None:
        self.draw.rounded_rectangle((*self.at(x0, y0), *self.at(x1, y1)), r * self.r, fill=fill,
                                    outline=None if fill else self.color, width=0 if fill else round(width * self.r))

    def fill(self, *points, color=None) -> None:
        self.draw.polygon([self.at(*p) for p in points], fill=color or self.color)


def _bell(p):
    p.disc(0, -0.72, 0.13)
    p.fill((-0.52, 0.4), (-0.47, -0.2), (-0.3, -0.52), (0, -0.66), (0.3, -0.52), (0.47, -0.2), (0.52, 0.4))
    p.line((-0.72, 0.42), (0.72, 0.42))
    p.disc(0, 0.7, 0.17)


def _calendar(p):
    p.box(-0.75, -0.6, 0.75, 0.78)
    p.box(-0.75, -0.6, 0.75, -0.15, fill=p.color)
    p.line((-0.36, -0.85), (-0.36, -0.5))
    p.line((0.36, -0.85), (0.36, -0.5))
    for x in (-0.36, 0, 0.36):
        for y in (0.14, 0.47):
            p.disc(x, y, 0.09)


def _clock(p):
    p.ring(0.85)
    p.line((0, -0.48), (0, 0), (0.34, 0.2))


def _battery(p):
    p.box(-0.85, -0.42, 0.68, 0.42)
    p.box(0.72, -0.17, 0.9, 0.17, r=0.05, fill=p.color)
    p.box(-0.66, -0.22, -0.38, 0.22, r=0.04, fill=p.color)


def _chip(p):
    p.box(-0.55, -0.55, 0.55, 0.55)
    for v in (-0.3, 0, 0.3):
        for a, b in (((v, -0.86), (v, -0.6)), ((v, 0.6), (v, 0.86)), ((-0.86, v), (-0.6, v)), ((0.6, v), (0.86, v))):
            p.line(a, b, width=0.11)
    p.box(-0.2, -0.2, 0.2, 0.2, r=0.05, fill=p.color)


def _note(p):
    p.disc(-0.45, 0.55, 0.26)
    p.disc(0.45, 0.4, 0.26)
    p.line((-0.26, 0.5), (-0.26, -0.6), (0.64, -0.78), (0.64, 0.35), width=0.14)
    p.line((-0.26, -0.45), (0.64, -0.62), width=0.14)


ICONS = {
    "bell": _bell, "calendar": _calendar, "clock": _clock, "battery": _battery, "chip": _chip, "music": _note,
    "check": lambda p: p.line((-0.68, 0.05), (-0.2, 0.52), (0.7, -0.5), width=0.24),
    "cross": lambda p: (p.line((-0.55, -0.55), (0.55, 0.55), width=0.24), p.line((-0.55, 0.55), (0.55, -0.55), width=0.24)),
    "warning": lambda p: (p.line((0, -0.75), (0.82, 0.65), (-0.82, 0.65), (0, -0.75)), p.line((0, -0.25), (0, 0.18)), p.disc(0, 0.43, 0.1)),
    "message": lambda p: (p.box(-0.82, -0.62, 0.82, 0.4), p.fill((-0.45, 0.35), (-0.05, 0.35), (-0.5, 0.82))),
    "light": lambda p: (p.disc(0, -0.2, 0.55), p.line((-0.22, 0.5), (0.22, 0.5), width=0.14), p.line((-0.16, 0.74), (0.16, 0.74), width=0.14)),
    "home": lambda p: (p.fill((-0.9, 0.02), (0, -0.8), (0.9, 0.02)), p.box(-0.6, -0.1, 0.6, 0.76, r=0.05, fill=p.color),
                       p.box(-0.17, 0.25, 0.17, 0.76, r=0.02, fill=(0, 0, 0))),
    "warm": lambda p: (p.line((0, -0.7), (0, 0.4), width=0.36), p.disc(0, 0.5, 0.34)),
}


def rgb(color: str) -> tuple[int, int, int]:
    text = str(color)
    if len(text) != 7 or text[0] != "#":
        raise ValueError(f"not a colour such as #ffaa00: {color!r}")
    try:
        return tuple(int(text[i:i + 2], 16) for i in (1, 3, 5))
    except ValueError:
        raise ValueError(f"not a colour such as #ffaa00: {color!r}") from None


def card(text: str = "", title: str = "", icon: str = "", color: str = "#ffffff") -> np.ndarray:
    """The display's image, 240 x 240 RGB."""
    if icon and icon not in ICONS:
        raise ValueError(f"no icon {icon!r} (there are: {', '.join(ICONS)})")
    ink = rgb(color)
    text, title = writable(text), writable(title)
    image = Image.new("RGB", (SIZE, SIZE))
    if icon:
        # Alone in the middle; above, with words.
        y, r = (120, 62) if not text and not title else (62, 31)
        fine = Image.new("RGB", (SIZE * FINE, SIZE * FINE))
        ICONS[icon](Pen(ImageDraw.Draw(fine), SIZE / 2 * FINE, y * FINE, r * FINE, ink))
        image = fine.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(image)
    top, bottom = 102 if icon else 50, 168 if title else 194
    if text:
        lines, size = fit(text, top, bottom, 72)
        step = size * 1.12
        for i, line in enumerate(lines):
            draw.text((SIZE / 2, (top + bottom) / 2 + (i - (len(lines) - 1) / 2) * step), line, font=font(size),
                      fill=ink if not icon else (255, 255, 255), anchor="mm")
    if title:
        size = next((s for s in (22, 20, 18, 16) if font(s).getlength(title) <= width_at(184 + s / 2)), 16)
        draw.text((SIZE / 2, 184), fit_line(title, width_at(192), size), font=font(size), fill=(172, 178, 188), anchor="mm")
    return np.asarray(image)


def fit_line(text: str, width: float, size: int) -> str:
    face = font(size)
    if face.getlength(text) <= width:
        return text
    while len(text) > 1 and face.getlength(text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


class Card:
    """A card for the engine, which shows it as it does a picture."""

    def __init__(self, image: np.ndarray):
        self.image = image

    def at(self, t: float) -> np.ndarray:
        if t >= FADE:
            return self.image
        return (self.image * max(0.0, t / FADE)).astype(np.uint8)
