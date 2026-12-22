"""What the robot shows by itself: the clips on the microSD card in its head. The firmware
shows them while no program has the robot (../../../2.Firmware/electronbot-zephyr/README.md).
The SDK makes them, from pictures, animations and videos, and takes them there.
"""

from __future__ import annotations

import itertools
import re
import subprocess
import sys
import threading
import unicodedata
from pathlib import Path
from typing import Iterable

import numpy as np

from . import sdk
from .faces import Face
from .reflexes import REFLEXES

SUFFIX = ".ebc"
LONGEST = 40                # characters of a title that go in the name; the robot takes 55, with the rest
FACE_SECONDS = 4.0
BACK = 0.4                  # seconds before its end when an expression goes back to the usual one
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def event_of(name: str) -> str | None:
    """What a clip's name makes it the answer to, as the firmware reads it: a wave, for
    "wave.ebc", "wave-2.ebc" and "Wave (2).ebc", but not for "waves.ebc"."""
    for event in REFLEXES:
        if re.match(rf"{event}(?![a-z_])", name, re.IGNORECASE):
            return event
    return None


def name_for(event: str | None, title: str, taken: Iterable[str]) -> str:
    """A name for a new clip. It says when the robot shows it: the event's ("wave.ebc", then
    "wave-2.ebc") or, for now and then, one after the title, such as a file's name."""
    there = {name.lower() for name in taken}
    base = event or _plain(title)
    if event is None and event_of(base + SUFFIX):
        base = f"my {base}"
    for n in itertools.count(1):
        name = f"{base}{SUFFIX}" if n == 1 else f"{base}-{n}{SUFFIX}"
        if name.lower() not in there:
            return name


def _plain(title: str) -> str:
    """The title without its suffix, with the characters that a clip's name may have."""
    stem = re.split(r"[/\\]", title)[-1]
    stem = stem.rpartition(".")[0] or stem
    words = unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode()     # "olá" is "ola"
    words = " ".join(re.sub(r"[^\w.()-]+", " ", words).split())
    return words[:LONGEST].strip(" .") or "clip"


def is_clip(data: bytes) -> bool:
    return sdk.module("ebclip").is_clip(data)


def from_file(path: Path, stop: threading.Event | None = None) -> bytes:
    """A clip from the file of an image, an animation, a video or a clip; ValueError says why
    not. Another process makes it: a long video takes memory and time, and the robot goes on
    meanwhile. `stop` ends it before that."""
    out = path.with_name(path.name + SUFFIX)
    with subprocess.Popen([sys.executable, str(sdk.FOLDER / "ebclip.py"), str(path), str(out)],
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                          creationflags=NO_WINDOW) as maker:
        while True:
            try:
                _, said = maker.communicate(timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                if stop is not None and stop.is_set():
                    maker.kill()
    if maker.returncode != 0:
        lines = said.decode(errors="replace").strip().splitlines() or ["it could not be converted"]
        raise ValueError(lines[-1].removeprefix("ebclip: "))
    return out.read_bytes()


def from_pictures(pictures: list[np.ndarray], milliseconds: list[int]) -> bytes:
    return sdk.module("ebclip").encode(pictures, milliseconds)


def pictures_of(clip: bytes, seconds: float) -> tuple[list[np.ndarray], list[int]]:
    """The first seconds of a clip, to show them here."""
    shown = sdk.module("ebclip").decode(clip, int(seconds * 1000))
    return shown.pictures, shown.milliseconds


def from_expression(name: str, color=None) -> bytes:
    """An expression for some seconds. It comes from the usual one and goes back to it, as
    that is what the robot shows before a clip and after it."""
    face = Face(seed=4)
    face.color = color
    ends = [round(1000 * (i + 1) / 30) for i in range(int(FACE_SECONDS * 30))]
    pictures = []
    face.render(0.0)
    face.show(name, 0.0)
    for end in ends:
        now = end / 1000
        if now >= FACE_SECONDS - BACK:
            face.show("neutral", now)
        pictures.append(face.render(now))
    return from_pictures(pictures, np.diff([0, *ends]).tolist())
