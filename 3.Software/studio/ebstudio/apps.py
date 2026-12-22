"""The programs that make the robot do more, started and stopped from the page.

Each is a folder of 3.Software with its own requirements, and a program of its own that uses
the Studio's API: if one fails, the Studio goes on. The Studio starts it with
`--studio URL --child`. It says how it goes with lines that begin with @ on its output
(client.say), and ends when its input is closed (client.leash), so none is left behind.
"""

from __future__ import annotations

import importlib.util
import logging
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


APPS = {app.name: app for app in (
    App("mimic", "mimic", "mimic.py", ("cv2", "numpy"), {"camera": ("0", "1", "2", "3", "demo")}),
    App("voice", "voice-assistant", "voice.py", ("faster_whisper", "piper_tts", "sounddevice"),
        {"brain": ("offline", "local", "claude"), "language": ("pt", "en")}),
    App("events", "pc-events", "events.py", ("numpy", "psutil", "soundcard"),
        {"sources": ("presence", "music", "notifications", "clock", "load", "battery"), "language": ("pt", "en")}, ("sources",)),
)}


class Runner:
    """One of the programs."""

    def __init__(self, app: App, software: Path = SOFTWARE):
        self.app, self.folder = app, software / app.folder
        self.process: subprocess.Popen | None = None
        self.note = ""
        self.lines: deque[str] = deque(maxlen=30)

    def missing(self) -> str:
        """What to install before it can run; "" when nothing."""
        absent = [m for m in self.app.needs if importlib.util.find_spec(m) is None]
        return f"pip install -r 3.Software/{self.app.folder}/requirements.txt" if absent else ""

    @property
    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self, url: str, chosen: dict[str, str]) -> None:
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
        if process is self.process and code != 0 and self.note in ("starting", "following", "waiting", "attentive", "watching", "dancing", "sleeping", ""):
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
    def __init__(self, software: Path = SOFTWARE):
        self.runners = {name: Runner(app, software) for name, app in APPS.items() if (software / app.folder).is_dir()}
        self.url = ""               # the Studio's, for them; set when it is known

    def switch(self, name: str, on: bool, chosen: dict[str, str]) -> None:
        runner = self.runners.get(name)
        if runner is None:
            raise ValueError(f"no app {name!r} (there are: {', '.join(self.runners) or 'none'})")
        if on:
            runner.start(self.url, chosen)
        else:
            runner.stop()

    def info(self) -> list[dict]:
        return [{"name": name, "missing": r.missing(), "options": {k: list(v) for k, v in r.app.options.items()},
                 "several": list(r.app.several)}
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
