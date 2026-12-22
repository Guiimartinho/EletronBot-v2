"""The robot at the other end: the host SDK's, on USB or emulated, or a stand-in in
Python for when the SDK is not built.

A link takes one frame at a time (the display's image and the six set-points) and says
where the joints are. It belongs to one thread, the engine's; what it says of the card in the
robot's head, and does with it, and a new firmware are for any other.
"""

from __future__ import annotations

import os
import threading

from . import sdk
from .clips import event_of
from .joints import LIMITS, NAMES

EMULATED = "loopback"
CARD_KB = 256 * 1024        # the emulated robot's card, as in the SDK


class LinkError(RuntimeError):
    """The robot cannot be opened, or stopped answering. The message says why."""


class Refused(LinkError):
    """The robot could not do what it was asked. `note` is why in one of the page's words, if
    there is one. Of its card: "no_card", "card_full" or "old_firmware" (it knows of none). Of a
    new firmware: "not_firmware", "no_bootloader" (it takes none), "went_back" (to the old one)
    or "not_back" (since it restarted). Of anything: "no_robot"."""

    def __init__(self, message: str, note: str = ""):
        super().__init__(message)
        self.note = note


HOLD = 1.0      # seconds the robot holds its pose if the Studio is gone, then it goes to rest


class SdkLink:
    """A robot through the host SDK (../../electronbot-sdk): "usb", "usb:VVVV:PPPP", or
    "loopback", the one the SDK emulates.

    `trouble` is what the robot says is wrong with its joints: {name: "blocked"} for one that
    met something and gave way, or "missing" for one whose servo does not answer. `senses` is
    what it noticed around it, as electronbot.Robot.senses() has it: None if it does not say."""

    def __init__(self, where: str, library: str | None = None):
        self.sdk = electronbot = sdk.module("electronbot")
        self.library = library
        self.error_type = electronbot.RobotError
        self.card_notes = {electronbot.ERR_NO_CARD: "no_card", electronbot.ERR_CARD_FULL: "card_full",
                           electronbot.ERR_NOT_SUPPORTED: "old_firmware"}
        self.update_notes = {electronbot.ERR_INVALID: "not_firmware", electronbot.ERR_NOT_SUPPORTED: "no_bootloader",
                             electronbot.ERR_FIRMWARE: "went_back", electronbot.ERR_TIMEOUT: "not_back"}
        self.quiet = threading.Condition()
        self.talking = 0            # how many threads talk with the robot of its card or its firmware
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
        self.firmware = self._version()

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
        self.bot.disconnect()               # a clip on its way, or an update, ends here
        with self.quiet:
            self.quiet.wait_for(lambda: not self.talking)
            self.bot.close()

    # -------------------------------- its card and its firmware, from any thread

    def _talk(self, run, notes=None):
        """The frames go on meanwhile, and the robot is not closed until this ends."""
        with self.quiet:
            self.talking += 1
        try:
            return run()
        except self.error_type as e:
            raise Refused(str(e), (notes or self.card_notes).get(e.code, "")) from None
        finally:
            with self.quiet:
                self.talking -= 1
                self.quiet.notify_all()

    def card(self) -> dict:
        """{"size": KB, "free": KB}"""
        return self._talk(self.bot.card)

    def clips(self) -> list[dict]:
        """[{"name": "wave.ebc", "size": bytes, "event": "wave"}, ...]"""
        return self._talk(self.bot.clips)

    def send_clip(self, name: str, data: bytes) -> None:
        self._talk(lambda: self.bot.send_clip(name, data))

    def remove_clip(self, name: str) -> None:
        self._talk(lambda: self.bot.remove_clip(name))

    def _version(self) -> str:
        """The version of its firmware; "" if it does not say, as the original one."""
        try:
            return self._talk(self.bot.firmware)
        except Refused:
            return ""

    def firmware_in(self, data: bytes) -> str:
        """The version of the firmware in the bytes of a file."""
        try:
            return self.sdk.firmware_version(data, self.library)
        except ValueError as e:
            raise Refused(str(e), "not_firmware") from None

    def update(self, data: bytes) -> None:
        """Put a new firmware in the robot, and wait until it runs it, or does not. It restarts:
        no frame goes out meanwhile."""
        self._talk(lambda: self.bot.update(data), self.update_notes)
        self.firmware = self._version()

    @property
    def sending(self) -> float | None:
        """How much of the clip or the firmware that another thread sends has gone, 0 to 1."""
        try:
            return self._talk(lambda: self.bot.sending)
        except Refused:                     # it is closed
            return None


class PythonLink:
    """An emulated robot without the SDK: the joints are where they were told to be, a
    frame later, if the motors are on. As in the firmware, a set-point out of its range is
    ignored."""

    def __init__(self):
        self.where, self.emulated, self.detail = EMULATED, True, "without the SDK"
        self.firmware = ""
        self.trouble: dict[str, str] = {}
        self.senses = {"event": None, "count": 0, "held": False, "accel": [0.0, 0.0, 1.0], "gestures": True, "motion": True}
        self.at = dict.fromkeys(NAMES, 0.0)
        self.shown = None
        self.frames = 0
        self.files: dict[str, bytes] = {}
        self.sending = None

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

    def card(self) -> dict:
        return {"size": CARD_KB, "free": CARD_KB - sum(-(-len(data) // 1024) for data in self.files.values())}

    def clips(self) -> list[dict]:
        return [{"name": name, "size": len(data), "event": event_of(name)} for name, data in self.files.items()]

    def send_clip(self, name: str, data: bytes) -> None:
        if len(data) > 1024 * self.card()["free"]:
            raise Refused(f"the card is full: {name}", "card_full")
        self.files[name] = bytes(data)

    def remove_clip(self, name: str) -> None:
        if self.files.pop(name, None) is None:
            raise Refused(f"no such clip on the card: {name}")

    def firmware_in(self, data: bytes) -> str:
        raise Refused("this robot has no firmware: it is emulated without the SDK, which is not built")


def sdk_library(path: str | None = None) -> str | None:
    """The SDK library's path, or None when it is not built."""
    return sdk.module("electronbot").find_library(path)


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
