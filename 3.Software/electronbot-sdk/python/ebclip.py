"""Clips: pictures and animations that the robot shows by itself, from its microSD card.

    python ebclip.py party.gif wave.ebc           an image, an animation or a video (videos
                                                  need opencv-python; the rest, pillow)
    python ebclip.py --info wave.ebc

Copy the clip to the folder `faces` of the card. One named after something the robot notices
(EVENTS in electronbot.py: wave.ebc, picked_up.ebc, ...) is its answer to that; with wave-2.ebc,
wave-3.ebc and so on it chooses among them. Any other name is for now and then.

    data = encode(pictures, milliseconds)         # each picture 240 x 240 x 3 bytes, RGB
    clip = decode(data)

The format, with every number little-endian:

    "EBC1", pictures (2 bytes), how many times to show them all (1), 0 (1), milliseconds of
    all the pictures (4)
    and for each picture:
    its milliseconds (2), then x, y, width and height (1 each) of the part that changes, of
    which there may be none, and that part's pixels, row by row: a byte n from 0 to 127, and
    n + 1 pixels; or a byte n from 128 to 255, and one pixel to repeat n - 126 times.
    A pixel is 2 bytes: 5 bits of red, 6 of green and 5 of blue, red the highest.
"""

from __future__ import annotations

import io
import struct
import sys
from pathlib import Path
from typing import Iterable, NamedTuple, Sequence

import numpy as np

SIZE = 240
MAGIC = b"EBC1"
HEAD = struct.Struct("<4sHBBI")
PICTURE = struct.Struct("<H4B")

FASTEST_MS = 33                 # the display takes as long to receive a whole picture
STILL_MS = 4000                 # how long a picture that does not move stays
ENOUGH_MS = 3000                # a shorter animation is shown again until it lasts this long
MOST_PICTURES = 1500            # 50 seconds at 30 pictures per second
MOST_PIXELS = 40_000_000        # of an image to read


class NotAnImage(ValueError):
    pass


class Clip(NamedTuple):
    pictures: list[np.ndarray]
    milliseconds: list[int]
    times: int


# ------------------------------------------------------------------ the format


def to_565(rgb: np.ndarray) -> np.ndarray:
    v = np.asarray(rgb).astype(np.uint32)
    r, g, b = (v[..., 0] * 31 + 127) // 255, (v[..., 1] * 63 + 127) // 255, (v[..., 2] * 31 + 127) // 255
    return (r << 11 | g << 5 | b).astype(np.uint16)


def from_565(pixels: np.ndarray) -> np.ndarray:
    v = np.asarray(pixels).astype(np.uint16)
    r, g, b = v >> 11, v >> 5 & 63, v & 31
    return np.stack([r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2], axis=-1).astype(np.uint8)


def _pack(pixels: np.ndarray) -> bytes:
    """The pixels of a part, in runs."""
    raw = pixels.astype("<u2").tobytes()
    starts = np.flatnonzero(np.concatenate(([True], pixels[1:] != pixels[:-1])))
    lengths = np.diff(np.append(starts, len(pixels)))
    out = bytearray()

    def as_they_are(begin: int, end: int) -> None:
        for i in range(begin, end, 128):
            n = min(128, end - i)
            out.append(n - 1)
            out.extend(raw[2 * i:2 * (i + n)])

    done = 0
    for k in np.flatnonzero(lengths >= 3).tolist():
        start, length = int(starts[k]), int(lengths[k])
        as_they_are(done, start)
        pixel = raw[2 * start:2 * start + 2]
        whole, rest = divmod(length, 129)
        out.extend((b"\xff" + pixel) * whole)
        if rest >= 2:
            out.append(126 + rest)
            out.extend(pixel)
            rest = 0
        done = start + length - rest
    as_they_are(done, len(pixels))
    return bytes(out)


def _unpack(data: bytes, at: int, count: int) -> tuple[np.ndarray, int]:
    """`count` pixels in runs, and where the data goes on after them."""
    runs = []
    while count > 0:
        control = data[at]
        if control > 127:
            run, end = control - 126, at + 3
            runs.append(data[at + 1:end] * run)
        else:
            run, end = control + 1, at + 3 + 2 * control
            runs.append(data[at + 1:end])
        count -= run
        at = end
    if count < 0:
        raise ValueError("a clip with too many pixels")
    if at > len(data):
        raise IndexError
    return np.frombuffer(b"".join(runs), "<u2"), at


def _pace(milliseconds: Sequence[int]) -> list[tuple[int, int]]:
    """(picture, how long) with none faster than the display can show: the next one that is
    slow enough has their time."""
    out: list[tuple[int, int]] = []
    owed = 0
    for i, ms in enumerate(milliseconds):
        owed += max(1, int(ms))
        if owed >= FASTEST_MS:
            out.append((i, owed))
            owed = 0
    if not out:
        return [(len(milliseconds) - 1, FASTEST_MS)]
    out[-1] = (out[-1][0], out[-1][1] + owed)
    return out


def encode(pictures: Sequence[np.ndarray], milliseconds: Sequence[int], times: int | None = None) -> bytes:
    """A clip with these pictures. `times`: how often to show them all; None: as often as it
    takes to be seen."""
    if not pictures or len(pictures) != len(milliseconds):
        raise ValueError("a clip needs pictures, and how long each one stays")
    before = None
    parts: list[list] = []              # [milliseconds, x, y, w, h, pixels]
    for i, ms in _pace(milliseconds):
        rgb = np.asarray(pictures[i])
        if rgb.shape != (SIZE, SIZE, 3):
            raise ValueError(f"a picture of {rgb.shape}, not {SIZE} x {SIZE} x 3")
        now = to_565(rgb)
        x = y = 0
        w = h = SIZE
        if before is not None:
            rows, columns = np.flatnonzero((now != before).any(axis=1)), np.flatnonzero((now != before).any(axis=0))
            if len(rows) == 0 and parts[-1][0] + ms <= 0xFFFF:
                parts[-1][0] += ms
                continue
            x = y = w = h = 0
            if len(rows):
                x, y = int(columns[0]), int(rows[0])
                w, h = int(columns[-1]) + 1 - x, int(rows[-1]) + 1 - y
        while ms > 0xFFFF:              # it stays for more than a minute
            parts.append([0xFFFF, x, y, w, h, now[y:y + h, x:x + w]])
            ms -= 0xFFFF
            x = y = w = h = 0
        parts.append([ms, x, y, w, h, now[y:y + h, x:x + w]])
        before = now
    if len(parts) > 0xFFFF:
        raise ValueError("too many pictures")
    total = sum(part[0] for part in parts)
    if times is None:
        times = 1 if len(parts) == 1 else -(-ENOUGH_MS // total)
    out = [HEAD.pack(MAGIC, len(parts), max(1, min(255, times)), 0, total)]
    for ms, x, y, w, h, pixels in parts:
        out.append(PICTURE.pack(ms, x, y, w, h))
        if w:
            out.append(_pack(pixels.reshape(-1)))
    return b"".join(out)


def decode(data: bytes, most_ms: int | None = None) -> Clip:
    """What encode() was given, with the display's colours; with `most_ms`, only the pictures
    that begin before that."""
    try:
        magic, count, times, _, _ = HEAD.unpack_from(data)
        if magic != MAGIC or not count:
            raise ValueError("not a clip")
        at = HEAD.size
        pictures, milliseconds = [], []
        now = np.zeros((SIZE, SIZE), np.uint16)
        for _ in range(count):
            if most_ms is not None and sum(milliseconds) >= most_ms:
                break
            ms, x, y, w, h = PICTURE.unpack_from(data, at)
            at += PICTURE.size
            if x + w > SIZE or y + h > SIZE:
                raise ValueError("a clip with a picture larger than the display")
            now = now.copy()
            pixels, at = _unpack(data, at, w * h)
            now[y:y + h, x:x + w] = pixels.reshape(h, w)
            pictures.append(from_565(now))
            milliseconds.append(ms)
    except (IndexError, struct.error):
        raise ValueError("a clip cut short") from None
    return Clip(pictures, milliseconds, times)


# ------------------------------------------------------------- images and videos


def read_image(source: bytes | str | Path, most: int = MOST_PICTURES) -> tuple[list[np.ndarray], list[int]]:
    """The pictures of an image or animation (whatever Pillow reads), given as its bytes or its
    file, and how long each one stays, cut square and scaled to the display. What is
    transparent is black."""
    from PIL import Image, ImageOps, ImageSequence

    pictures, milliseconds = [], []
    try:
        with Image.open(io.BytesIO(source) if isinstance(source, bytes) else source) as image:
            if image.width * image.height > MOST_PIXELS:
                raise ValueError("the image is too large")
            for frame in ImageSequence.Iterator(image):
                milliseconds.append(int(max(20, frame.info.get("duration", 100) or 100)))
                rgba = ImageOps.exif_transpose(frame).convert("RGBA")
                rgba = ImageOps.fit(rgba, (SIZE, SIZE), Image.Resampling.LANCZOS)
                black = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
                pictures.append(np.asarray(Image.alpha_composite(black, rgba).convert("RGB")))
                if len(pictures) >= most:
                    break
    except (OSError, SyntaxError, Image.DecompressionBombError) as e:
        raise NotAnImage(f"not an image that can be shown: {e}") from None
    return pictures, milliseconds


def read_video(path: str | Path, most: int = MOST_PICTURES) -> tuple[list[np.ndarray], list[int]]:
    """The same for a video, at 30 pictures per second at the most."""
    try:
        import cv2
    except ImportError:
        raise ValueError("videos need opencv-python (pip install opencv-python)") from None
    video = cv2.VideoCapture(str(path))
    try:
        each = 1000 / (video.get(cv2.CAP_PROP_FPS) or 30)
        pictures, milliseconds = [], []
        seen = shown = 0.0              # milliseconds of the video
        while len(pictures) < most:
            ok, bgr = video.read()
            if not ok:
                break
            seen += each
            if seen - shown < FASTEST_MS - 0.5:
                continue
            h, w = bgr.shape[:2]
            side = min(h, w)
            y, x = (h - side) // 2, (w - side) // 2
            square = cv2.resize(bgr[y:y + side, x:x + side], (SIZE, SIZE), interpolation=cv2.INTER_AREA)
            pictures.append(square[..., ::-1].copy())
            milliseconds.append(round(seen) - round(shown))
            shown = seen
    finally:
        video.release()
    if not pictures:
        raise ValueError("not an image or a video that can be read")
    return pictures, milliseconds


def is_clip(source: bytes | str | Path) -> bool:
    if isinstance(source, bytes):
        return source.startswith(MAGIC)
    with open(source, "rb") as file:
        return file.read(len(MAGIC)) == MAGIC


def convert(source: bytes | str | Path) -> bytes:
    """A clip from an image or animation, given as its bytes or its file, or from a video's
    file. What is a clip already stays as it is."""
    if is_clip(source):
        data = source if isinstance(source, bytes) else Path(source).read_bytes()
        decode(data)                    # it says what is wrong with it
        return data
    try:
        pictures, milliseconds = read_image(source)
    except NotAnImage:
        if isinstance(source, bytes):
            raise
        pictures, milliseconds = read_video(source)
    if len(pictures) == 1:
        milliseconds = [STILL_MS]
    return encode(pictures, milliseconds)


def main(arguments: Iterable[str]) -> int:
    given = list(arguments)
    try:
        if len(given) == 2 and given[0] == "--info":
            data = Path(given[1]).read_bytes()
            decode(data)                # it says what is wrong with it
        elif len(given) == 2:
            data = convert(given[0])
            Path(given[1]).write_bytes(data)
        else:
            print("usage: ebclip.py PICTURE CLIP.ebc | --info CLIP.ebc", file=sys.stderr)
            return 2
    except (OSError, ValueError) as e:
        print(f"ebclip: {e}", file=sys.stderr)
        return 1
    _, count, times, _, total = HEAD.unpack_from(data)
    print(f"{given[1]}: {count} pictures, {total / 1000:.1f} s"
          f"{f', shown {times} times' if times > 1 else ''}, {(len(data) + 1023) // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
