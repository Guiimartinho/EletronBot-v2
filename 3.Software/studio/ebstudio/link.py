"""The robot at the other end: the host SDK's, on USB or emulated, or a stand-in in
Python for when the SDK is not built.

A link takes one frame at a time (the display's image and the six set-points) and says
where the joints are. It belongs to one thread, the engine's.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .joints import LIMITS, NAMES

SDK_PYTHON = Path(__file__).resolve().parents[2] / "electronbot-sdk" / "python"
EMULATED = "loopback"


class LinkError(RuntimeError):
    """The robot cannot be opened, or stopped answering. The message says why."""


HOLD = 1.0      # seconds the robot holds its pose if the Studio is gone, then it goes to rest


class SdkLink:
    """A robot through the host SDK (../../electronbot-sdk): "usb", "usb:VVVV:PPPP", or
    "loopback", the one the SDK emulates.

    `trouble` is what the robot says is wrong with its joints: {name: "blocked"} for one that
    met something and gave way, or "missing" for one whose servo does not answer. `senses` is
    what it noticed around it, as electronbot.Robot.senses() has it: None if it does not say."""

    def __init__(self, where: str, library: str | None = None):
        electronbot = _binding()
        self.error_type = electronbot.RobotError
        self.where = where
        self.emulated = where == EMULATED
        self.detail = "electronbot-sdk " + electronbot.version(library)
        self.trouble: dict[str, str] = {}
        self.senses: dict | None = None
        try:
            self.bot = electronbot.Robot(where, library=library)
            self.bot.set_hold(HOLD)
        except electronbot.RobotError as e:
            raise LinkError(str(e)) from None

    def send(self, rgb, pose: dict[str, float], motors: bool) -> dict[str, float]:
        """Send a frame; the joints as the robot last reported them."""
        try:
            self.bot.set_image(rgb)
            self.bot.set_joints([pose[name] for name in NAMES], motors)
            self.bot.sync()
            health = self.bot.health() or {}
            self.trouble = {NAMES[j - 1]: what for what in ("blocked", "missing") for j in health.get(what, [])}
            self.senses = self.bot.senses()
            return dict(zip(NAMES, self.bot.joints()))
        except self.error_type as e:
            raise LinkError(str(e)) from None

    def notice(self, event: str) -> None:
        """The emulated robot only: have it notice something."""
        self.bot.loopback_notice(event)

    def close(self) -> None:
        self.bot.close()


class PythonLink:
    """An emulated robot without the SDK: the joints are where they were told to be, a
    frame later, if the motors are on. As in the firmware, a set-point out of its range is
    ignored."""

    def __init__(self):
        self.where, self.emulated, self.detail = EMULATED, True, "without the SDK"
        self.trouble: dict[str, str] = {}
        self.senses = {"event": None, "count": 0, "held": False, "accel": [0.0, 0.0, 1.0], "gestures": True, "motion": True}
        self.at = dict.fromkeys(NAMES, 0.0)
        self.shown = None
        self.frames = 0

    def send(self, rgb, pose: dict[str, float], motors: bool) -> dict[str, float]:
        before = dict(self.at)
        if motors:
            for name, angle in pose.items():
                if LIMITS[name][0] <= angle <= LIMITS[name][1]:
                    self.at[name] = angle
        self.shown = rgb
        self.frames += 1
        return before

    def notice(self, event: str) -> None:
        held = {"picked_up": True, "shaken": True, "put_down": False}.get(event, self.senses["held"])
        self.senses = {**self.senses, "event": event, "count": (self.senses["count"] + 1) % 16, "held": held}

    def close(self) -> None:
        pass


def _binding():
    if str(SDK_PYTHON) not in sys.path:
        sys.path.append(str(SDK_PYTHON))
    import electronbot
    return electronbot


def sdk_library(path: str | None = None) -> str | None:
    """The SDK library's path, or None when it is not built."""
    return _binding().find_library(path)


def open_link(where: str | None = None, library: str | None = None):
    """The robot at `where`: "usb", "usb:VVVV:PPPP", "loopback" (emulated), or "auto": the
    one on USB if there is one, or else the emulated one."""
    where = where or os.environ.get("ELECTRONBOT_ROBOT") or "auto"
    built = sdk_library(library)
    if where == "auto":
        if built is None:
            return PythonLink()
        try:
            return SdkLink("usb", library)
        except LinkError:
            return SdkLink(EMULATED, library)
    if built is None:
        if where == EMULATED:
            return PythonLink()
        raise LinkError("the SDK library is not built: see 3.Software/electronbot-sdk/README.md")
    return SdkLink(where, library)
