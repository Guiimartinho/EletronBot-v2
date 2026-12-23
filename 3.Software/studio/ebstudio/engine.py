"""The Studio's engine: the one thing that talks to the robot.

Thirty times a second it works out where the joints should be (what the page asked for, or
the move being played), takes them there safely (joints.Mover), draws the face, sends the
frame and reads the joints back. Everything else, the page and the programs that use the
API, asks the engine; its methods can be called from any thread.
"""

from __future__ import annotations

import io
import logging
import random
import re
import threading
import time
from collections import deque

import numpy as np
from PIL import Image, ImageOps, ImageSequence

from . import clips, joints
from .cards import Card, card
from .faces import LOOKS, SIZE, Face, color_of
from .link import LinkError, Refused, open_link
from .moves import Move, from_recording
from .reflexes import HELD, REFLEXES, Reflex, falling

log = logging.getLogger("ebstudio")

FPS = 30
RESTING_FPS = 2             # with no real robot, once nobody has used it for
REST_AFTER = 10.0           # so many seconds
RETRY = 2.0                 # seconds between tries to reach a robot that went away
FREE = 1.0                  # so long after somebody moved the joints, they may answer to what it notices
RECORD_SECONDS = 300.0
CLIP_SECONDS = 5.0              # of a clip that goes to the card, to see it
CARD_MS = 5000                  # for how long a clip shows an icon and some words
PICTURE_FRAMES = 300            # 50 MB
PICTURE_PIXELS = 40_000_000
WHERE = re.compile(r"auto|usb|loopback|usb:[0-9a-fA-F]{1,4}:[0-9a-fA-F]{1,4}")


class Picture:
    """An image for the display, still or animated, cut square and scaled to 240x240."""

    def __init__(self, data: bytes):
        self.data = data
        self.frames: list[np.ndarray] = []
        self.ends: list[float] = []
        t = 0.0
        try:
            with Image.open(io.BytesIO(data)) as image:
                if image.width * image.height > PICTURE_PIXELS:
                    raise ValueError("the image is too large")
                for frame in ImageSequence.Iterator(image):
                    wait = max(20, frame.info.get("duration", 100) or 100) / 1000
                    # The transparent parts are black, as the display is.
                    rgba = ImageOps.exif_transpose(frame).convert("RGBA")
                    rgba = ImageOps.fit(rgba, (SIZE, SIZE), Image.Resampling.LANCZOS)
                    black = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
                    self.frames.append(np.asarray(Image.alpha_composite(black, rgba).convert("RGB")))
                    t += wait
                    self.ends.append(t)
                    if len(self.frames) >= PICTURE_FRAMES:
                        break
        except (OSError, SyntaxError, Image.DecompressionBombError) as e:
            raise ValueError(f"not an image that can be shown: {e}") from None

    def at(self, t: float) -> np.ndarray:
        if len(self.frames) == 1:
            return self.frames[0]
        i = int(np.searchsorted(self.ends, t % self.ends[-1], side="right"))
        return self.frames[min(i, len(self.frames) - 1)]


class ClipPicture(Picture):
    """The first seconds of a clip."""

    def __init__(self, data: bytes):
        self.data = data
        self.frames, milliseconds = clips.pictures_of(data, CLIP_SECONDS)
        self.ends = (np.cumsum(milliseconds) / 1000).tolist()


class Playing:
    """A move under way. It first takes the robot to where the move starts. `own`: nobody
    asked for it, it is the robot's answer to something."""

    def __init__(self, move: Move, loop: bool, start: float, own: bool = False):
        self.move, self.loop, self.t, self.own = move, loop, start, own
        self.running = False        # False while it goes to the first pose
        self.paused = False


class Engine:
    def __init__(self, where: str | None = None, library: str | None = None, clock=time.monotonic,
                 opener=open_link, seed: int | None = None):
        self.clock, self.opener, self.library = clock, opener, library
        self.lock = threading.RLock()
        self.link = None
        self.error = ""
        self.wanted = where or "auto"
        self.asked: str | None = self.wanted    # the robot to open at the next tick
        self.retry_at = 0.0
        self.motors = False
        self.updating = ""                      # the version of the firmware that is going to the robot

        self.mover = joints.Mover()
        self.target = dict.fromkeys(joints.NAMES, 0.0)
        self.measured = dict.fromkeys(joints.NAMES, 0.0)
        self.playing: Playing | None = None
        self.used = -100.0                  # when somebody last moved the joints

        self.senses: dict | None = None     # what the robot noticed around it (link.SdkLink)
        self.reacts = True                  # whether it answers to that
        self.reflex: tuple[Reflex, float] | None = None     # its answer, and since when
        self.told: deque[str] = deque()     # what the emulated robot has to notice

        self.rng = random.Random(seed)
        self.face = Face(seed)
        self.expression = "neutral"
        self.passing: tuple[str, float] | None = None       # an expression for a while: (name, until)
        self.looked = -100.0
        self.wander = 0.0
        self.level, self.level_until = 0.0, 0.0
        self.picture: tuple[Picture | Card, float, float | None] | None = None      # (picture, since, until)
        self.image = np.zeros((SIZE, SIZE, 3), np.uint8)

        self.samples: list[tuple[float, dict[str, float], str]] | None = None
        self.frame = 0
        self.times: deque[float] = deque(maxlen=FPS + 1)
        self.last: float | None = None
        self.on_frame = None                # called on the engine's thread after each tick
        self.watching = 0                   # how many pages are open
        self.attended = clock()             # when somebody last used it
        self.called = threading.Event()
        self.thread: threading.Thread | None = None
        self.stopping = threading.Event()

    # -------------------------------------------------------- the thread

    def start(self) -> None:
        self.thread = threading.Thread(target=self._run, name="ebstudio-engine", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        """Center the robot, let go of the motors and close it."""
        self.stopping.set()
        self.called.set()
        if self.thread is not None:
            self.thread.join(timeout=10)
            self.thread = None

    def attend(self) -> None:
        """Somebody is using it: a page or a program."""
        self.attended = self.clock()
        self.called.set()

    def _alone(self) -> bool:
        """Whether it may rest, as on a server all night: nobody uses it, and nothing is going on.
        A real robot always gets its thirty frames a second."""
        return (not self.watching and self.clock() - self.attended > REST_AFTER
                and (self.link is None or self.link.emulated)
                and self.playing is None and self.samples is None and self.sending() is None)

    def _run(self) -> None:
        due = self.clock()
        while not self.stopping.is_set():
            self.called.clear()             # before it looks, so that no call is lost
            try:
                self.tick(self.clock())
            except Exception:               # a bug must not leave the robot unattended
                log.exception("the engine stumbled")
                time.sleep(0.2)
            if self._alone():
                self.called.wait(1 / RESTING_FPS)
                due = self.clock()
                continue
            due = max(due + 1 / FPS, self.clock() - 1 / FPS)
            wait = due - self.clock()
            if wait > 0:
                time.sleep(wait)
        self._goodbye()

    def _goodbye(self) -> None:
        if self.link is None:
            return
        try:
            if self.motors:                 # home, then the motors off
                rest = dict.fromkeys(joints.NAMES, 0.0)
                for _ in range(int(2.5 * FPS)):
                    if self.mover.still(rest):
                        break
                    self.link.send(self.image, self.mover.step(rest, 1 / FPS), True)
                    time.sleep(1 / FPS)
            for _ in range(0 if self.updating else 2):          # it rests then, and goes on by itself
                self.link.send(np.zeros_like(self.image), self.mover.at, False)
        except LinkError:
            pass
        self.link.close()
        self.link = None

    # ------------------------------------------------------------- a tick

    def tick(self, now: float) -> None:
        dt = 1 / FPS if self.last is None else min(max(now - self.last, 0.0), 0.1)
        self.last = now
        self._connect(now)
        with self.lock:
            pose = self.mover.step(*self._goal(dt))
            self.image = self._draw(now)
            image, motors, link = self.image, self.motors, None if self.updating else self.link
        measured = None
        if link is not None:
            try:
                if self.told:
                    link.notice(self.told.popleft())
                measured = link.send(image, pose, motors)       # on USB this waits for the robot
            except LinkError as e:
                self._lost(str(e), now)
        with self.lock:
            if measured is not None:
                self.measured = measured
                if not motors and not self.motors:              # they are where a hand left them
                    self.mover.jump(measured)
                self._feel(link.senses, now)
            self._record(now)
            self.frame += 1
            self.times.append(now)
        if self.on_frame is not None:
            self.on_frame()

    def _connect(self, now: float) -> None:
        with self.lock:
            where, self.asked = self.asked, None
        if where is not None:
            self.wanted = where
            if self.link is not None:
                self.link.close()
                self.link = None
        elif self.link is not None or now < self.retry_at:
            return
        try:
            link = self.opener(self.wanted, self.library)
        except LinkError as e:
            with self.lock:
                self.error, self.retry_at, self.motors = str(e), now + RETRY, False
            return
        with self.lock:
            self.link, self.error, self.senses = link, "", None
            self.told.clear()
            # A real robot stays limp until somebody turns the motors on: nobody knows
            # how its joints were left. Then they start from where they are.
            self.motors = link.emulated
        log.info("robot: %s (%s)", link.where, link.detail)

    def _lost(self, why: str, now: float) -> None:
        log.warning("the robot stopped answering: %s", why)
        self.link.close()
        with self.lock:
            self.link, self.error, self.retry_at, self.senses = None, why, now + RETRY, None
            self.motors, self.playing = False, None

    def _goal(self, dt: float) -> tuple[dict[str, float], float, bool]:
        """(where the joints should go, the step, whether that place moves by itself)."""
        p = self.playing
        if p is None:
            return self.target, dt, False
        if not p.running:
            goal = {**self.target, **p.move.pose(p.t)}
            if not self.mover.still(goal, 0.5):
                return goal, dt, False
            p.running = True
        elif not p.paused:
            p.t += dt
            if p.t >= p.move.duration:
                if p.loop and p.move.duration > 0:
                    p.t %= p.move.duration
                else:
                    self.target.update(p.move.pose(p.move.duration))
                    self.playing = None
                    return self.target, dt, False
        return {**self.target, **p.move.pose(p.t)}, dt, True

    def _feel(self, senses: dict | None, now: float) -> None:
        """Answer to what the robot noticed since the last frame."""
        before, self.senses = self.senses, senses
        if not self.reacts or not senses or not before or senses["count"] == before["count"]:
            return
        reflex = REFLEXES.get(senses["event"])
        if reflex is None:                  # a newer firmware's
            return
        self.passing = reflex.face, now + reflex.seconds
        self.reflex = reflex, now
        if senses["held"]:
            if self.playing is not None and self.playing.own:
                self.playing = None
        elif self.motors and self.playing is None and now - self.used >= FREE:
            answer = reflex.answer(self.target)
            if answer is not None:
                self.playing = Playing(answer, False, 0.0, own=True)

    def _draw(self, now: float) -> np.ndarray:
        if self.passing is not None and now >= self.passing[1]:
            self.passing = None
        held = self.reacts and self.senses is not None and self.senses["held"]
        name = self.expression
        if self.updating:                   # as the robot shows by itself
            name = "asleep"
        if self.playing is not None:
            name = self.playing.move.face(self.playing.t) or name
        if held and name == "neutral":      # nobody chose another
            name = HELD
        if self.passing is not None:
            name = self.passing[0]
        self.face.show(name, now)
        reflex, since = self.reflex or (None, now)
        if reflex is not None and now - since >= reflex.seconds:
            reflex = self.reflex = None
        if reflex is not None and reflex.look:
            place = int((now - since) / reflex.seconds * len(reflex.look))
            self.face.look(*reflex.look[min(place, len(reflex.look) - 1)])
        elif held:
            self.face.look(*falling(self.senses["accel"]))
        elif now - self.looked > 4 and now >= self.wander:      # nobody says where: look around
            home = self.rng.random() < 0.45
            self.face.look(*((0, 0) if home else (self.rng.uniform(-0.8, 0.8), self.rng.uniform(-0.4, 0.4))))
            self.wander = now + self.rng.uniform(1.2, 3.8)
        self.face.level = self.level if now < self.level_until else 0.0
        if self.picture is not None:
            picture, since, until = self.picture
            if until is None or now < until:
                return picture.at(now - since)
            self.picture = None
        return self.face.render(now)

    def _record(self, now: float) -> None:
        if self.samples is None:
            return
        if not self.samples or now - self.samples[0][0] <= RECORD_SECONDS:
            self.samples.append((now, dict(self.mover.at), self.face.name))

    # ----------------------------------------------------- what to ask for

    def connect(self, where: str) -> None:
        """Change to another robot: "auto", "usb", "usb:VVVV:PPPP" or "loopback"."""
        if not WHERE.fullmatch(str(where)):
            raise ValueError(f"no such robot: {where!r}")
        with self.lock:
            self.asked, self.error, self.playing = where, "", None

    def set_motors(self, on: bool) -> None:
        with self.lock:
            on = bool(on) and self.link is not None and not self.updating
            if on and not self.motors:
                # Start from where the joints are, and stay there until told to go.
                self.mover.jump(self.measured)
                self.target = dict(self.mover.at)
            self.motors = on
            if not on:
                self.playing = None

    def set_joints(self, values: dict[str, float], soft: bool = False) -> None:
        """Send joints somewhere, in degrees. It ends a move that was being played; with
        `soft`, the move goes on, and nothing else happens."""
        clean = {}
        for name, angle in values.items():
            if name not in joints.LIMITS:
                raise ValueError(f"no joint {name!r} (there are: {', '.join(joints.NAMES)})")
            if isinstance(angle, bool) or not isinstance(angle, (int, float)):
                raise ValueError(f"{name}: not a number of degrees")
            clean[name] = joints.clamp_joint(name, angle)
        with self.lock:
            if self.playing is not None:
                if soft:
                    return
                self.target.update(self.mover.at)
                self.playing = None
            self.target.update(clean)
            self.used = self.clock()

    def center(self) -> None:
        self.set_joints(dict.fromkeys(joints.NAMES, 0.0))

    def show(self, name: str, seconds: float | None = None) -> None:
        """Change the expression, for good or for some seconds. It takes a picture away."""
        if name not in LOOKS:
            raise ValueError(f"no expression {name!r} (there are: {', '.join(LOOKS)})")
        with self.lock:
            self.picture = None
            if seconds is None:
                self.expression, self.passing = name, None
            else:
                self.passing = name, self.clock() + max(0.0, float(seconds))

    def look(self, x: float, y: float) -> None:
        with self.lock:
            self.face.look(x, y)
            self.looked = self.clock()

    def set_color(self, color: str | None) -> None:
        """The eyes' colour, "#rrggbb"; None for white."""
        numbers = color_of(color)
        with self.lock:
            self.face.color = numbers

    def speak(self, level: float) -> None:
        """How loud the robot is speaking now, 0 to 1: the eyes follow the voice."""
        with self.lock:
            self.level, self.level_until = joints.clamp(float(level), 0.0, 1.0), self.clock() + 0.3

    def show_picture(self, data: bytes, seconds: float | None = None) -> None:
        picture = Picture(data)
        with self.lock:
            now = self.clock()
            self.picture = picture, now, None if seconds is None else now + max(0.0, float(seconds))

    def show_card(self, seconds: float = 5.0, **words) -> None:
        """Show an icon and a few words for a while (cards.card)."""
        image = Card(card(**words))
        with self.lock:
            now = self.clock()
            self.picture = image, now, now + max(0.0, float(seconds))

    def clear_picture(self) -> None:
        with self.lock:
            self.picture = None

    # -------------------------------- the card in its head, and its firmware

    def _robot(self):
        """The robot, to talk with it of its card. That may take seconds: the frames go on."""
        with self.lock:
            if self.link is None:
                raise Refused("there is no robot", "no_robot")
            return self.link

    def card(self) -> dict:
        """The card in the robot's head, in KB, and the clips on it. With no card, `note` says
        why, in one of the page's words."""
        try:
            robot = self._robot()
            return {"card": robot.card(), "clips": robot.clips(), "note": ""}
        except Refused as e:
            if not e.note:
                raise
            return {"card": None, "clips": [], "note": e.note}

    def keep(self, clip: bytes, event: str | None, title: str, show: bool = False) -> str:
        """Put a clip on the card, for when the robot notices something or, with no `event`, for
        now and then; the name it gets. With `show`, the display shows how it begins."""
        robot = self._robot()
        name = clips.name_for(event, title, [c["name"] for c in robot.clips()])
        if show:
            picture = ClipPicture(clip)
            with self.lock:
                now = self.clock()
                self.picture = picture, now, now + min(CLIP_SECONDS, picture.ends[-1])
        robot.send_clip(name, clip)
        return name

    def sending(self) -> float | None:
        """How much of what keep() or update() is sending has gone, 0 to 1."""
        link = self.link
        return None if link is None else link.sending

    def forget(self, name: str) -> None:
        """Take a clip off the card."""
        self._robot().remove_clip(name)

    def update(self, data: bytes) -> str:
        """Put a new firmware in the robot, from the bytes of its file; the version that it runs
        then. It takes half a minute or so, and the robot gets no frames meanwhile: it goes to
        rest, and restarts."""
        robot = self._robot()
        version = robot.firmware_in(data)
        with self.lock:
            if self.updating:
                raise Refused("the robot is being updated")
            self.updating, self.playing, self.motors = version, None, False
        log.info("the robot's firmware: %s, and now %s", robot.firmware, version)
        try:
            robot.update(data)
            return robot.firmware
        finally:
            with self.lock:
                self.updating = ""
                if self.link is robot:      # and as when it was connected
                    self.motors = robot.emulated

    def showing(self) -> bytes:
        """What the display shows now, to keep it: the file of a picture, or else a clip."""
        with self.lock:
            picture, name, color = self.picture and self.picture[0], self.face.name, self.face.color
        if isinstance(picture, Picture):
            return picture.data
        if isinstance(picture, Card):
            return clips.from_pictures([picture.image], [CARD_MS])
        return clips.from_expression(name, color)

    # ------------------------------------------------------------- and moves

    def play(self, move: Move, loop: bool | None = None, start: float = 0.0) -> None:
        with self.lock:
            if not self.motors:
                raise ValueError("the motors are off")
            self.playing = Playing(move, move.loop if loop is None else bool(loop),
                                   joints.clamp(float(start), 0.0, move.duration))

    def notice(self, event: str) -> None:
        """Have the emulated robot notice something (one of reflexes.REFLEXES), as if there were
        a hand in front of it, or around it."""
        if event not in REFLEXES:
            raise ValueError(f"it does not notice {event!r} (it does: {', '.join(REFLEXES)})")
        with self.lock:
            if self.link is None or not self.link.emulated:
                raise ValueError("only the emulated robot can be told what to notice")
            self.told.append(event)

    def pause(self, on: bool = True) -> None:
        with self.lock:
            if self.playing is not None:
                self.playing.paused = bool(on)

    def seek(self, t: float) -> None:
        with self.lock:
            if self.playing is not None:
                self.playing.t = joints.clamp(float(t), 0.0, self.playing.move.duration)
                self.playing.running = False

    def stop_move(self) -> None:
        """Stop where it is."""
        self.set_joints({})

    def record(self, on: bool, title: str = "") -> Move | None:
        """Start recording what the robot does, or stop and get it as a move."""
        with self.lock:
            if on:
                self.samples = []
                return None
            samples, self.samples = self.samples, None
        if samples is None:
            raise ValueError("nothing is being recorded")
        return from_recording(samples, title)

    # ------------------------------------------------------- what there is

    def state(self) -> dict:
        with self.lock:
            p, link, color = self.playing, self.link, self.face.color
            span = self.times[-1] - self.times[0] if len(self.times) > 1 else 0.0
            recorded = None if self.samples is None else 0.0
            if self.samples:
                recorded = round(self.samples[-1][0] - self.samples[0][0], 2)
            return {
                "robot": {"connected": link is not None, "where": link.where if link else self.wanted,
                          "emulated": bool(link and link.emulated), "detail": link.detail if link else "",
                          "firmware": link.firmware if link else "", "error": self.error},
                "motors": self.motors,
                "fps": round((len(self.times) - 1) / span, 1) if span > 0 else 0.0,
                "target": _rounded(joints.safe(self.target if p is None else {**self.target, **p.move.pose(p.t)})),
                "joints": _rounded(self.measured),
                "trouble": dict(link.trouble) if link else {},
                "senses": None if self.senses is None else {**self.senses, "accel": [round(a, 2) for a in self.senses["accel"]]},
                "reacts": self.reacts,
                "expression": self.expression,
                "face": self.face.name,
                "picture": self.picture is not None,
                "color": None if color is None else "#%02x%02x%02x" % tuple(int(c) for c in color),
                "move": None if p is None else {"name": p.move.name, "title": p.move.title, "t": round(p.t, 3),
                                                "duration": p.move.duration, "loop": p.loop, "paused": p.paused},
                "recording": recorded,
            }

    def display(self) -> tuple[int, np.ndarray]:
        """(number of the frame, the image on the robot's display)."""
        with self.lock:
            return self.frame, self.image


def _rounded(pose: dict[str, float]) -> dict[str, float]:
    return {name: round(float(angle), 2) for name, angle in pose.items()}
