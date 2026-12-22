"""The programs that make the robot do more, started and stopped from the page.

Each is a folder of 3.Software with its own requirements, and a program of its own that uses
the Studio's API: if one fails, the Studio goes on. The Studio starts it with
`--studio URL --child`, and with what the user wrote for it, such as an address or a password,
in environment variables: EB_ and the field's name. It says how it goes with lines that begin
with @ on its output (client.say), and ends when its input is closed (client.leash), so none
is left behind.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import os
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path
from typing import NamedTuple

log = logging.getLogger("ebstudio")
SOFTWARE = Path(__file__).resolve().parents[2]


class App(NamedTuple):
    name: str
    folder: str
    script: str
    needs: tuple[str, ...]          # Python modules
    options: dict[str, tuple]       # what the page may choose: {option: allowed values}
    several: tuple[str, ...] = ()   # the options of which it may choose more than one
    fields: dict[str, str] = {}     # what the user writes: {field: "text" or "password"}


APPS = {app.name: app for app in (
    App("mimic", "mimic", "mimic.py", ("cv2", "numpy"), {"camera": ("0", "1", "2", "3", "demo")}),
    App("voice", "voice-assistant", "voice.py", ("faster_whisper", "piper_tts", "sounddevice"),
        {"brain": ("offline", "local", "claude"), "language": ("pt", "en")}),
    App("events", "pc-events", "events.py", ("numpy", "psutil", "soundcard"),
        {"sources": ("presence", "music", "notifications", "clock", "load", "battery"), "language": ("pt", "en")}, ("sources",),
        {"calendar": "text"}),
    App("home", "home-assistant", "home.py", ("paho.mqtt",), {"language": ("pt", "en")},
        fields={"broker": "text", "user": "text", "password": "password"}),
)}


class Settings:
    """What the user wrote for each program, kept in a file: {program: {field: text}}."""

    def __init__(self, path: Path | None = None):
        self.path = path
        self.values: dict[str, dict[str, str]] = {}
        try:
            if path is not None:
                self.values = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            log.warning("%s cannot be read: %s", path, e)

    def of(self, name: str) -> dict[str, str]:
        return self.values.get(name, {})

    def put(self, name: str, written: dict[str, str]) -> None:
        self.values[name] = {**self.of(name), **written}
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # There may be a password in it: for its owner's eyes only, where the system can.
        with open(self.path, "w", encoding="utf-8", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
            json.dump(self.values, f, indent=1, ensure_ascii=False)


# What they say while all goes well: if one ends then, its last line says more.
GOING = ("", "starting", "following", "waiting", "attentive", "watching", "dancing", "sleeping", "connecting", "at_home")


def _installed(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except ModuleNotFoundError:             # not even what it is part of
        return False


class Runner:
    """One of the programs."""

    def __init__(self, app: App, software: Path = SOFTWARE):
        self.app, self.folder = app, software / app.folder
        self.process: subprocess.Popen | None = None
        self.note = ""
        self.lines: deque[str] = deque(maxlen=30)

    def missing(self) -> str:
        """What to install before it can run; "" when nothing."""
        absent = [m for m in self.app.needs if not _installed(m)]
        return f"pip install -r 3.Software/{self.app.folder}/requirements.txt" if absent else ""

    @property
    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self, url: str, chosen: dict[str, str], written: dict[str, str] | None = None) -> None:
        if self.running:
            return
        words = self.missing()
        if words:
            raise ValueError(words)
        extra = []
        for option, value in chosen.items():
            values = str(value).split(",") if option in self.app.several else [str(value)]
            if not set(values) <= set(self.app.options.get(option, ())):
                raise ValueError(f"{self.app.name}: no such {option}: {value!r}")
            extra += [f"--{option}", str(value)]
        self.note = "starting"
        self.lines.clear()
        self.process = subprocess.Popen(
            [sys.executable, "-u", str(self.folder / self.app.script), "--studio", url, "--child", *extra],
            cwd=self.folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            # Not in the command line, which every program of the computer can see.
            env={**os.environ, **{f"EB_{field.upper()}": text for field, text in (written or {}).items() if text}},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        threading.Thread(target=self._listen, args=(self.process,), daemon=True).start()

    def _listen(self, process: subprocess.Popen) -> None:
        for raw in process.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            if line.startswith("@"):
                self.note = line[1:]
            elif line:
                self.lines.append(line)
                log.info("%s: %s", self.app.name, line)
        code = process.wait()
        if process is self.process and code != 0 and self.note in GOING:
            self.note = self.lines[-1] if self.lines else f"it ended with code {code}"

    def stop(self, seconds: float = 4.0) -> None:
        process, self.process = self.process, None
        self.note = ""
        if process is None or process.poll() is not None:
            return
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(seconds)
        except subprocess.TimeoutExpired:
            log.warning("%s did not end by itself", self.app.name)
            process.kill()
            process.wait()


class Apps:
    def __init__(self, software: Path = SOFTWARE, settings: Path | None = None):
        self.runners = {name: Runner(app, software) for name, app in APPS.items() if (software / app.folder).is_dir()}
        self.settings = Settings(settings)
        self.url = ""               # the Studio's, for them; set when it is known

    def switch(self, name: str, on: bool, chosen: dict[str, str]) -> None:
        runner = self.runners.get(name)
        if runner is None:
            raise ValueError(f"no app {name!r} (there are: {', '.join(self.runners) or 'none'})")
        if not on:
            runner.stop()
            return
        written = {field: chosen.pop(field) for field in runner.app.fields if field in chosen}
        for field, text in written.items():
            if not isinstance(text, str) or len(text) > 1000 or not text.isprintable():
                raise ValueError(f"{name}: `{field}` must be a line of text")
        if written:
            self.settings.put(name, written)
        runner.start(self.url, chosen, self.settings.of(name))

    def info(self) -> list[dict]:
        """What the page shows of each. Of a password, only whether there is one."""
        def field(name: str, key: str, kind: str) -> dict:
            text = self.settings.of(name).get(key, "")
            return {"type": kind, "set": bool(text), "value": "" if kind == "password" else text}

        return [{"name": name, "missing": r.missing(), "options": {k: list(v) for k, v in r.app.options.items()},
                 "several": list(r.app.several), "fields": {k: field(name, k, kind) for k, kind in r.app.fields.items()}}
                for name, r in self.runners.items()]

    def state(self) -> dict[str, dict]:
        """Those that run, or that ended badly: {name: {"on": bool, "note": words}}."""
        return {name: {"on": r.running, "note": r.note} for name, r in self.runners.items() if r.running or r.note}

    def close(self) -> None:
        threads = [threading.Thread(target=r.stop) for r in self.runners.values()]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
