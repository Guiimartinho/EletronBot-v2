"""What the robot does about what happens: its expressions, moves and cards, through the
Studio's API."""

from __future__ import annotations

import random
import time

# While something is shown or said, for how long nothing less important is.
WORDS = {
    "pt": {"in": "em {n} minutos", "now": "agora", "battery": "bateria", "passed": "Pronto!", "failed": "Falhou"},
    "en": {"in": "in {n} minutes", "now": "now", "battery": "battery", "passed": "Done!", "failed": "Failed"},
}


def move(title: str, *keys, face: str | None = None) -> dict:
    """An inline move: (seconds, {joint: degrees}), ...; the expression from its start."""
    out = [{"t": t, "joints": joints} for t, joints in keys]
    if face:
        out[0]["face"] = face
    return {"title": title, "keys": out}


UP = {"right_pitch": 100, "right_roll": 10, "head": 9}
DOWN = {"right_pitch": 0, "right_roll": 0, "head": 0}
NOTICE = move("Notice", (0, DOWN), (0.4, UP), (0.6, {**UP, "right_roll": 24}), (0.8, UP), (1.0, {**UP, "right_roll": 24}), (1.2, UP),
              (1.7, DOWN), face="surprised")
PANT = move("Pant", (0, {"head": 0, "left_pitch": 0, "right_pitch": 0}), (0.6, {"head": -11, "left_pitch": 14, "right_pitch": 14}),
            (1.0, {"head": -5}), (1.4, {"head": -12}), (1.8, {"head": -5}), (2.2, {"head": -12}),
            (3.0, {"head": 0, "left_pitch": 0, "right_pitch": 0}), face="tired")

# Dances: what to do at each beat, over and over: body, head, left pitch, right pitch, both rolls.
DANCES = [
    [(17, -8, 26, 48, 10), (-17, 8, 48, 26, 10)],
    [(12, 9, 105, 12, 14), (0, -8, 30, 30, 8), (-12, 9, 12, 105, 14), (0, -8, 30, 30, 8)],
    [(0, 10, 78, 78, 26), (0, -9, 28, 28, 6)],
    [(24, 5, 40, 40, 18), (8, -7, 20, 60, 10), (-24, 5, 40, 40, 18), (-8, -7, 60, 20, 10)],
]


class Reactor:
    def __init__(self, studio, language: str = "pt", clock=time.monotonic, seed: int | None = None, tell=print):
        self.studio, self.words, self.clock, self.tell = studio, WORDS[language], clock, tell
        self.random = random.Random(seed)
        self.asleep = False
        self.dancing = False
        self.beats = 0
        self.dance = DANCES[0]
        self.last: dict[tuple, float] = {}

    def __call__(self, event: tuple) -> None:
        kind, *rest = event
        if self.asleep and kind not in ("back", "meeting"):
            return                                      # let it sleep: nobody is there to see
        getattr(self, f"_{kind}")(*rest)

    def _seldom(self, what: tuple, seconds: float) -> bool:
        """Whether this has not happened for so long."""
        now = self.clock()
        if now - self.last.get(what, -1e9) < seconds:
            return False
        self.last[what] = now
        return True

    def _show(self, play: dict | str | None = None, **card) -> None:
        self.studio.call("card", **card)
        if play is not None and not self.dancing:
            self.studio.call("play", **({"name": play} if isinstance(play, str) else {"move": play}))

    # ------------------------------------------------------------ events

    def _away(self) -> None:
        self.asleep, self.dancing = True, False
        self.tell("sleeping")
        self.studio.call("face", expression="asleep")
        self.studio.call("play", name="sleep")

    def _back(self, minutes: float) -> None:
        self.asleep = False
        self.tell("watching")
        self.studio.call("face", expression="happy")
        self.studio.call("play", name="stretch" if minutes >= 30 else "wave")
        self.studio.call("face", expression="neutral")

    def _hour(self, text: str) -> None:
        self._show("yes", text=text, icon="clock", seconds=5)

    def _meeting(self, title: str, minutes: int) -> None:
        when = self.words["in"].format(n=minutes) if minutes else self.words["now"]
        self._show(NOTICE, text=title, title=when, icon="calendar", color="#5fd7ff", seconds=9)

    def _notification(self, app: str) -> None:
        # A chat that does not stop is one thing that happens, not twenty.
        if self._seldom(("notification", app), 20):
            self._show(NOTICE, text="" if app == "?" else app, icon="bell" if app == "?" else "message", color="#c9a2ff", seconds=4)

    def _busy(self, what: str, percent: int) -> None:
        if self._seldom(("busy", what), 1800):
            self._show(PANT, text=f"{what} {percent}%", icon="chip", color="#ffd35c", seconds=5)

    def _battery(self, percent: int) -> None:
        self._show("sulk", text=f"{percent}%", title=self.words["battery"], icon="battery", color="#ff6a5e", seconds=6)

    # ------------------------------------------------------------- music

    def _music(self, tempo: int) -> None:
        if tempo:
            self.dancing, self.beats = True, 0
            self.tell("dancing")
            self.dance = self.random.choice(DANCES)
            self.studio.call("face", expression="excited" if tempo > 112 else "happy")
        elif self.dancing:
            self.dancing = False
            self.tell("watching")
            self.studio.call("joints", soft=True, head=0, body=0, left_pitch=0, right_pitch=0, left_roll=0, right_roll=0)
            self.studio.call("face", expression="neutral")

    def _beat(self, tempo: int) -> None:
        if not self.dancing:
            return
        if self.beats and self.beats % 16 == 0:         # another step now and then
            self.dance = self.random.choice([d for d in DANCES if d is not self.dance])
        body, head, left, right, roll = self.dance[self.beats % len(self.dance)]
        self.beats += 1
        self.studio.call("joints", soft=True, body=body, head=head, left_pitch=left, right_pitch=right, left_roll=roll, right_roll=roll)

    # ----------------------------------------------------- programs (run.py)

    def started(self) -> None:
        self.studio.call("face", expression="thinking")

    def finished(self, name: str, code: int, seconds: float) -> None:
        self.studio.call("face", expression="neutral")
        lasted = f"{seconds:.0f} s" if seconds < 90 else f"{seconds / 60:.0f} min"
        if code == 0:
            self._show("celebrate", text=self.words["passed"], title=f"{name}, {lasted}", icon="check", color="#7dffa8", seconds=5)
        else:
            self._show("sulk", text=self.words["failed"], title=f"{name} ({code})", icon="cross", color="#ff6a5e", seconds=8)
