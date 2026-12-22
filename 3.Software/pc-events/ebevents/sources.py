"""What happens on the computer, as events for react.py: tuples such as ("away",) or
("notification", "Teams").

Each source is asked now and then (`every`, in seconds) and answers with what is new. One that
this computer cannot have raises Unavailable, with the reason, and the others go on.
"""

from __future__ import annotations

import datetime
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

from .beat import RATE, Beat


class Unavailable(RuntimeError):
    """This computer does not have it."""


# -------------------------------------------------------------- presence


def idle_seconds() -> float:
    """How long nobody has touched the keyboard or the mouse."""
    if sys.platform == "win32":
        import ctypes

        class LastInput(ctypes.Structure):
            _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]

        last = LastInput(ctypes.sizeof(LastInput))
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last)):
            raise Unavailable("Windows does not say when the last input was")
        return ((ctypes.windll.kernel32.GetTickCount() - last.time) & 0xFFFFFFFF) / 1000
    for command in (["xprintidle"], ["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor", "--object-path",
                                     "/org/gnome/Mutter/IdleMonitor/Core", "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime"]):
        if shutil.which(command[0]):
            done = subprocess.run(command, capture_output=True, text=True, timeout=5)
            digits = re.search(r"\d+(?=\D*$)", done.stdout)
            if done.returncode == 0 and digits:
                return int(digits.group()) / 1000
    raise Unavailable("install xprintidle, or use GNOME")


class Presence:
    """("away",) when nobody has touched the computer for some minutes, and ("back", minutes)."""

    every = 1.0

    def __init__(self, minutes: float = 5.0, idle=idle_seconds):
        self.limit, self.idle = 60 * minutes, idle
        self.away, self.longest = False, 0.0
        idle()

    def __call__(self) -> list[tuple]:
        idle = self.idle()
        if self.away:
            if idle < self.longest:
                self.away = False
                return [("back", self.longest / 60)]
            self.longest = idle
        elif idle >= self.limit:
            self.away, self.longest = True, idle
            return [("away",)]
        return []


# ----------------------------------------------------- clock and calendar


class Clock:
    """("hour", "14:00") at each hour."""

    every = 1.0

    def __init__(self, now=datetime.datetime.now):
        self.now, self.last = now, now().hour

    def __call__(self) -> list[tuple]:
        now = self.now()
        if now.hour == self.last:
            return []
        self.last = now.hour
        return [("hour", now.strftime("%H:%M"))] if now.minute < 2 else []


class Calendar:
    """("meeting", title, minutes left) some minutes before each one, and when it starts, from
    an .ics file or address."""

    every = 20.0
    BEFORE = (5, 0)
    REFRESH = 900.0

    def __init__(self, where: str, now=None, clock=time.monotonic):
        try:
            import icalendar
            import recurring_ical_events
        except ImportError:
            raise Unavailable("pip install icalendar recurring-ical-events") from None
        self.icalendar, self.recurring = icalendar, recurring_ical_events
        self.where, self.clock = where, clock
        self.now = now or (lambda: datetime.datetime.now().astimezone())
        self.said: set[tuple] = set()
        self.read_at = -1e9
        self.calendar = None
        self._read()

    def _read(self) -> None:
        self.read_at = self.clock()
        if "://" in self.where:
            import urllib.request
            with urllib.request.urlopen(self.where.replace("webcal://", "https://"), timeout=20) as r:
                data = r.read()
        else:
            data = Path(self.where).read_bytes()
        self.calendar = self.icalendar.Calendar.from_ical(data)

    def __call__(self) -> list[tuple]:
        if self.clock() - self.read_at > self.REFRESH:
            try:
                self._read()
            except (OSError, ValueError):
                pass                                    # what it read before is still good
        now, out = self.now(), []
        soon = now + datetime.timedelta(minutes=max(self.BEFORE) + 1)
        for event in self.recurring.of(self.calendar).between(now - datetime.timedelta(minutes=1), soon):
            start = event["DTSTART"].dt
            if not isinstance(start, datetime.datetime):
                continue                                # a whole day is not a meeting
            left = (start.astimezone(now.tzinfo) - now).total_seconds() / 60
            for minutes in self.BEFORE:
                key = (str(event.get("UID")), start.isoformat(), minutes)
                if minutes - 1 < left <= minutes + 0.35 and key not in self.said:
                    self.said.add(key)
                    out.append(("meeting", str(event.get("SUMMARY") or "?"), minutes))
        return out


# --------------------------------------------------------- the computer


class Load:
    """("busy", "CPU" or "GPU", percent) when it has worked at its limit for a while."""

    every = 5.0
    LIMIT, WHILE = 92.0, 30.0

    def __init__(self, cpu=None, gpu=None):
        if cpu is None:
            import psutil
            psutil.cpu_percent()
            cpu = psutil.cpu_percent
        self.read = {"CPU": cpu, "GPU": gpu or self._gpu}
        self.nvidia = shutil.which("nvidia-smi")
        self.since = dict.fromkeys(self.read, 0.0)

    def _gpu(self) -> float:
        if not self.nvidia:
            return 0.0
        try:
            out = subprocess.run([self.nvidia, "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=4, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return max((float(line) for line in out.stdout.split()), default=0.0)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            self.nvidia = None                          # it does not work here: do not ask again
            return 0.0

    def __call__(self) -> list[tuple]:
        out = []
        for name, read in self.read.items():
            percent = read()
            self.since[name] = self.since[name] + self.every if percent >= self.LIMIT else 0.0
            if self.since[name] == self.WHILE:
                out.append(("busy", name, round(percent)))
        return out


class Battery:
    """("battery", percent) when it is getting empty, at 20, 10 and 5 %."""

    every = 30.0
    STEPS = (20, 10, 5)

    def __init__(self, read=None):
        if read is None:
            import psutil
            read = getattr(psutil, "sensors_battery", lambda: None)
        if read() is None:
            raise Unavailable("there is no battery")
        self.read, self.said = read, 100

    def __call__(self) -> list[tuple]:
        battery = self.read()
        if battery is None or battery.power_plugged:
            self.said = 100
            return []
        step = min((s for s in self.STEPS if battery.percent <= s), default=100)
        if step >= self.said:
            return []
        self.said = step
        return [("battery", round(battery.percent))]


# --------------------------------------------------------- notifications


def app_in(line: str, state: dict) -> str | None:
    """The program of a notification, from the lines of `dbus-monitor`: the first string after
    the call to Notify."""
    if "member=Notify" in line:
        state["next"] = True
    elif state.get("next") and (found := re.match(r'\s*string "(.*)"', line)):
        state["next"] = False
        return found.group(1) or "?"
    return None


class Notifications:
    """("notification", program). Only the program's name: what it says is not read."""

    every = 2.0

    def __init__(self):
        self.names: queue.Queue = queue.Queue()
        if sys.platform == "win32":
            self._windows()
        else:
            self._linux()

    def _windows(self) -> None:
        try:
            from winrt.windows.ui.notifications import NotificationKinds
            from winrt.windows.ui.notifications.management import UserNotificationListener, UserNotificationListenerAccessStatus
        except ImportError:
            raise Unavailable("pip install winrt-Windows.UI.Notifications.Management~=3.2.1") from None
        self.listener, self.kinds = UserNotificationListener.current, NotificationKinds.TOAST
        if self.listener.get_access_status() != UserNotificationListenerAccessStatus.ALLOWED:
            raise Unavailable("allow it in Settings, Privacy, Notifications")
        self.known = {n.id for n in self._all()}

    def _all(self):
        import asyncio

        async def ask():
            return list(await self.listener.get_notifications_async(self.kinds))
        return asyncio.run(ask())

    def _linux(self) -> None:
        if not shutil.which("dbus-monitor"):
            raise Unavailable("install dbus (dbus-monitor)")
        self.monitor = subprocess.Popen(["dbus-monitor", "--session", "interface='org.freedesktop.Notifications',member='Notify'"],
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)

        def listen():
            state: dict = {}
            for line in self.monitor.stdout:
                name = app_in(line, state)
                if name:
                    self.names.put(name)
        threading.Thread(target=listen, daemon=True).start()

    def __call__(self) -> list[tuple]:
        if sys.platform == "win32":
            for n in self._all():
                if n.id not in self.known:
                    self.known.add(n.id)
                    try:
                        self.names.put(n.app_info.display_info.display_name)
                    except OSError:
                        self.names.put("?")
        out = []
        while not self.names.empty():
            out.append(("notification", self.names.get()))
        return out


# ----------------------------------------------------------------- music


class Music:
    """("music", tempo) when it starts, ("beat", tempo) a little before each one, and
    ("music", 0) when it stops. It listens to what the computer plays, which stays in memory."""

    every = 0.0

    def __init__(self, blocks=None):
        """`blocks`: an iterator over the sound, in place of the computer's."""
        self.blocks = blocks or self._computer()
        self.events: queue.Queue = queue.Queue()
        self.ended = False
        self.error = ""
        threading.Thread(target=self._listen, daemon=True).start()

    @staticmethod
    def _computer():
        try:
            import soundcard
        except (ImportError, OSError) as e:
            raise Unavailable(f"pip install soundcard ({e})") from None
        try:
            speaker = soundcard.default_speaker()
            microphone = soundcard.get_microphone(str(speaker.id), include_loopback=True)
        except (RuntimeError, IndexError, AssertionError) as e:
            raise Unavailable(f"nothing plays sound here: {e}") from None

        def blocks():
            with microphone.recorder(samplerate=RATE, channels=1, blocksize=1024) as recorder:
                while True:
                    yield recorder.record(numframes=512)[:, 0]
        return blocks()

    def _listen(self) -> None:
        beat, playing = Beat(), False
        try:
            for block in self.blocks:
                if self.ended:
                    return
                beats = beat.feed(np.asarray(block, np.float32))
                if beat.playing and beat.period and not playing:
                    playing = True
                    self.events.put(("music", round(beat.tempo)))
                for _ in beats:
                    self.events.put(("beat", round(beat.tempo)))
                if playing and not beat.playing:
                    playing = False
                    self.events.put(("music", 0))
        except (RuntimeError, OSError) as e:            # the sound output was changed or taken away
            self.error = str(e)

    def __call__(self) -> list[tuple]:
        out = []
        while not self.events.empty():
            out.append(self.events.get())
        return out

    def close(self) -> None:
        self.ended = True
