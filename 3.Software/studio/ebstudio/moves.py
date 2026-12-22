"""Moves: what the joints and the face do over a few seconds, as JSON.

    {"format": 1, "name": "yes", "title": "Yes", "loop": false,
     "keys": [{"t": 0.0, "joints": {"head": 0}, "face": "happy"},
              {"t": 0.3, "joints": {"head": 12}},
              {"t": 0.6, "joints": {"head": 0}}]}

A key says where some of the joints are at a time, in degrees, and may change the
expression. Between keys the joints go smoothly, without overshoot. A joint that a move
never names stays where it was.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from bisect import bisect_right
from pathlib import Path

import numpy as np

from . import faces, joints

FORMAT = 1
MAX_SECONDS, MAX_KEYS = 600.0, 5000
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
BUILT_IN = Path(__file__).with_name("moves")


class MoveError(ValueError):
    """A move that cannot be used; the message says what is wrong with it."""


def slug(title: str) -> str:
    """A file name for a title: "Olá, Mundo!" is "ola-mundo"."""
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:64].strip("-") or "move"


class Track:
    """One joint's values over time: smooth, at rest at both ends, and never beyond the
    keys on either side (monotone cubic interpolation, Fritsch and Butland)."""

    def __init__(self, points: list[tuple[float, float]]):
        self.t = [t for t, _ in points]
        self.v = [v for _, v in points]
        n = len(points)
        step = [self.t[i + 1] - self.t[i] for i in range(n - 1)]
        rate = [(self.v[i + 1] - self.v[i]) / step[i] for i in range(n - 1)]
        self.slope = [0.0] * n
        for i in range(1, n - 1):
            if rate[i - 1] * rate[i] > 0:
                a, b = 2 * step[i] + step[i - 1], step[i] + 2 * step[i - 1]
                self.slope[i] = (a + b) / (a / rate[i - 1] + b / rate[i])

    def at(self, t: float) -> float:
        i = bisect_right(self.t, t) - 1
        if i < 0:
            return self.v[0]
        if i >= len(self.t) - 1:
            return self.v[-1]
        h = self.t[i + 1] - self.t[i]
        u = (t - self.t[i]) / h
        return ((1 + 2 * u) * (1 - u) ** 2 * self.v[i] + u * (1 - u) ** 2 * h * self.slope[i]
                + u * u * (3 - 2 * u) * self.v[i + 1] + u * u * (u - 1) * h * self.slope[i + 1])

    def values(self, times: np.ndarray) -> np.ndarray:
        """at() for many times at once, all of them between the first key and the last."""
        t, v, slope = (np.asarray(x, float) for x in (self.t, self.v, self.slope))
        i = np.clip(np.searchsorted(t, times, side="right") - 1, 0, len(t) - 2)
        h = t[i + 1] - t[i]
        u = (times - t[i]) / h
        return ((1 + 2 * u) * (1 - u) ** 2 * v[i] + u * (1 - u) ** 2 * h * slope[i]
                + u * u * (3 - 2 * u) * v[i + 1] + u * u * (u - 1) * h * slope[i + 1])


class Move:
    def __init__(self, keys: list[dict], name: str = "", title: str = "", loop: bool = False):
        self.keys = keys
        self.name = name
        self.title = title or name
        self.loop = loop
        self.duration = keys[-1]["t"]
        points: dict[str, list[tuple[float, float]]] = {}
        for key in keys:
            for joint, angle in key["joints"].items():
                points.setdefault(joint, []).append((key["t"], angle))
        self.tracks = {joint: Track(p) for joint, p in points.items()}
        self.faces = [(key["t"], key["face"]) for key in keys if key.get("face")]

    def pose(self, t: float) -> dict[str, float]:
        """The joints this move has, at time t."""
        return {joint: track.at(t) for joint, track in self.tracks.items()}

    def face(self, t: float) -> str | None:
        """The expression at time t; None before the first one."""
        now = None
        for start, name in self.faces:
            if start > t + 1e-9:
                break
            now = name
        return now

    # ------------------------------------------------------------- JSON

    @classmethod
    def from_dict(cls, data) -> Move:
        if not isinstance(data, dict):
            raise MoveError("a move is a JSON object")
        if data.get("format", FORMAT) != FORMAT:
            raise MoveError(f"unknown move format: {data['format']!r}")
        raw = data.get("keys")
        if not isinstance(raw, list) or not raw:
            raise MoveError("a move needs `keys`: a list with one or more")
        if len(raw) > MAX_KEYS:
            raise MoveError(f"too many keys: {len(raw)} (at most {MAX_KEYS})")
        keys = [_key(k, i) for i, k in enumerate(raw)]
        keys.sort(key=lambda k: k["t"])
        for a, b in zip(keys, keys[1:]):
            if b["t"] - a["t"] < 1e-3:
                raise MoveError(f"two keys at {a['t']:g} s")
        first = keys[0]["t"]
        if first > 0:                       # a move starts at 0
            for k in keys:
                k["t"] = round(k["t"] - first, 4)
        title = str(data.get("title") or data.get("name") or "").strip()[:80]
        name = str(data.get("name") or slug(title))
        if not NAME.match(name):
            raise MoveError(f"bad name {name!r}: small letters, digits, - and _ only")
        return cls(keys, name, title or name, bool(data.get("loop", False)))

    def to_dict(self) -> dict:
        return {"format": FORMAT, "name": self.name, "title": self.title, "loop": self.loop,
                "duration": self.duration, "keys": self.keys}


def _key(key, i: int) -> dict:
    where = f"key {i + 1}"
    if not isinstance(key, dict):
        raise MoveError(f"{where} is not an object")
    t = key.get("t")
    if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t) or not 0 <= t <= MAX_SECONDS:
        raise MoveError(f"{where}: `t` must be a time from 0 to {MAX_SECONDS:g} s")
    angles = key.get("joints", {})
    if not isinstance(angles, dict):
        raise MoveError(f"{where}: `joints` must be an object, such as {{\"head\": 10}}")
    out = {}
    for joint, angle in angles.items():
        if joint not in joints.LIMITS:
            raise MoveError(f"{where}: no joint {joint!r} (there are: {', '.join(joints.NAMES)})")
        if isinstance(angle, bool) or not isinstance(angle, (int, float)) or not math.isfinite(angle):
            raise MoveError(f"{where}: {joint} is not a number of degrees")
        low, high = joints.LIMITS[joint]
        if not low - 1e-6 <= angle <= high + 1e-6:
            raise MoveError(f"{where}: {joint} at {angle:g}: its range is {low:g} to {high:g} degrees")
        out[joint] = joints.clamp(float(angle), low, high)
    clean = {"t": round(float(t), 4), "joints": out}
    face = key.get("face")
    if face:
        if face not in faces.LOOKS:
            raise MoveError(f"{where}: no expression {face!r} (there are: {', '.join(faces.NAMES)})")
        clean["face"] = face
    return clean


def load(path: Path) -> Move:
    try:
        return Move.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except json.JSONDecodeError as e:
        raise MoveError(f"{path.name} is not JSON: {e}") from None


class Library:
    """The moves that come with the Studio, and the user's own in a folder."""

    def __init__(self, folder: Path | None = None):
        self.folder = folder
        self.built_in = {p.stem: load(p) for p in sorted(BUILT_IN.glob("*.json"))}

    def _file(self, name: str) -> Path:
        if not NAME.match(name):
            raise MoveError(f"bad name {name!r}: small letters, digits, - and _ only")
        if self.folder is None:
            raise MoveError("there is no folder to save moves in")
        return self.folder / f"{name}.json"

    def all(self) -> list[tuple[Move, bool]]:
        """(move, whether it is the user's), by title. A file that is not a move is left out."""
        own = {}
        if self.folder is not None and self.folder.is_dir():
            for path in sorted(self.folder.glob("*.json")):
                try:
                    move = load(path)
                except (MoveError, OSError):
                    continue
                move.name = path.stem
                if NAME.match(move.name):
                    own[move.name] = move
        out = [(m, False) for name, m in self.built_in.items() if name not in own] + [(m, True) for m in own.values()]
        return sorted(out, key=lambda item: (item[1], item[0].title.lower()))

    def get(self, name: str) -> Move:
        for move, _ in self.all():
            if move.name == name:
                return move
        raise KeyError(name)

    def save(self, move: Move) -> Path:
        path = self._file(move.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        part.write_text(json.dumps(move.to_dict(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        part.replace(path)
        return path

    def delete(self, name: str) -> None:
        """Delete one of the user's moves. The built-in ones stay."""
        path = self._file(name)
        if not path.is_file():
            raise KeyError(name)
        path.unlink()


# --------------------------------------------------------------- recording


def thin(times: np.ndarray, angles: np.ndarray, keep: set[int], tolerance: float) -> list[int]:
    """The samples to keep as keys, besides `keep`: played back, with its smooth curves, the
    move is within `tolerance` degrees of every sample. `angles` has a column per joint."""
    keep = {0, len(times) - 1} | keep
    while True:
        keys = sorted(keep)
        off = np.zeros(len(times))
        for column in angles.T:
            track = Track([(times[i], column[i]) for i in keys])
            off = np.maximum(off, np.abs(track.values(times) - column))
        # Between two keys, the sample farthest from the curve is the next key.
        worst = [a + int(np.argmax(off[a:b])) for a, b in zip(keys, keys[1:])]
        more = {i for i in worst if off[i] > tolerance} - keep
        if not more:
            return keys
        keep |= more


def from_recording(samples: list[tuple[float, dict[str, float], str]], title: str = "", tolerance: float = 1.0) -> Move:
    """A move from what was recorded: (time, pose, expression), many times a second. Only
    the joints that moved are in it, and only the keys it needs."""
    if len(samples) < 2:
        raise MoveError("nothing was recorded")
    times = np.array([t for t, _, _ in samples]) - samples[0][0]
    # Two frames in the same instant cannot be two keys.
    fresh = np.concatenate([[True], np.diff(times) > 2e-3])
    samples, times = [s for s, ok in zip(samples, fresh) if ok], times[fresh]
    angles = np.array([[pose[j] for j in joints.NAMES] for _, pose, _ in samples])
    moved = [i for i in range(len(joints.NAMES)) if np.ptp(angles[:, i]) > tolerance]
    changes = {i for i in range(len(samples)) if i == 0 or samples[i][2] != samples[i - 1][2]}
    keys = []
    for i in thin(times, angles[:, moved], changes, tolerance):
        key = {"t": round(float(times[i]), 3), "joints": {joints.NAMES[j]: round(float(angles[i, j]), 1) for j in moved}}
        if i in changes:
            key["face"] = samples[i][2]
        keys.append(key)
    return Move.from_dict({"title": title, "name": slug(title), "keys": keys})
