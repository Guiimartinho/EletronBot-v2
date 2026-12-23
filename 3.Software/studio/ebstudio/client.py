"""The Studio's API for other Python programs, with nothing but the standard library.

    from ebstudio.client import Client

    studio = Client()                               # the Studio on this computer
    studio.call("play", name="wave")
    studio.call("joints", body=30, head=5)
    print(studio.state()["joints"])

The commands are those of the API (../README.md). It keeps one connection, so it can send
the joints thirty times a second; several threads may share it.

For a Studio on another computer, give Client() the address that its page shows in *Phone*,
or put it in the variable EBSTUDIO_URL: then every program here finds it.
"""

from __future__ import annotations

import http.client
import json
import os
import sys
import threading
import time
from urllib.parse import parse_qs, urlencode, urlsplit

URL = "http://127.0.0.1:8023"


class StudioError(RuntimeError):
    """The Studio refused something; the message says why."""


class Client:
    """The Studio at `url` or, without it, at EBSTUDIO_URL or on this computer. Its key may be in
    the address, as `?key=`."""

    def __init__(self, url: str | None = None, key: str | None = None, timeout: float = 5.0):
        url = url or os.environ.get("EBSTUDIO_URL") or URL
        parts = urlsplit(url if "://" in url else f"http://{url}")
        key = key or parse_qs(parts.query).get("key", [""])[0]
        self.host, self.port, self.timeout = parts.hostname or "127.0.0.1", parts.port or 80, timeout
        self.here = self.host in ("127.0.0.1", "localhost", "::1")      # the Studio is on this computer
        self.headers = {"Authorization": f"Bearer {key}"} if key else {}
        self.lock = threading.Lock()
        self.connection: http.client.HTTPConnection | None = None

    def request(self, method: str, path: str, body: bytes | None = None) -> bytes:
        """Raises OSError when the Studio is not there."""
        with self.lock:
            for fresh in (self.connection is None, True):
                if self.connection is None:
                    self.connection = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
                try:
                    self.connection.request(method, path, body, self.headers)
                    response = self.connection.getresponse()
                    data = response.read()
                    break
                except (OSError, http.client.HTTPException) as e:
                    self.connection.close()
                    self.connection = None
                    if fresh:                   # an old connection may have been closed: once more
                        raise e if isinstance(e, OSError) else ConnectionError(str(e)) from None
        if response.status >= 400:
            try:
                words = json.loads(data)["error"]
            except (ValueError, KeyError, TypeError):
                words = f"{response.status} {response.reason}"
            raise StudioError(words)
        return data

    def call(self, command: str, **args):
        """Run a command of the API; its result."""
        return json.loads(self.request("POST", f"/api/{command}", json.dumps(args).encode()))["result"]

    def state(self) -> dict:
        return json.loads(self.request("GET", "/api/state"))

    def info(self) -> dict:
        return json.loads(self.request("GET", "/api/info"))

    def picture(self, data: bytes, seconds: float | None = None) -> None:
        """Show an image file's bytes on the robot's display."""
        self.request("POST", "/api/picture" + ("" if seconds is None else f"?seconds={seconds}"), data)

    def clips(self) -> dict:
        """The card in the robot's head, and the clips on it."""
        return json.loads(self.request("GET", "/api/clips"))

    def keep(self, data: bytes = b"", event: str = "", title: str = "") -> str:
        """Put a clip on the robot's card, from the bytes of a picture, an animation, a video or
        a clip or, with none, from what its display shows; the name it gets. The robot shows it
        when it notices `event` or, with none, now and then. A long video needs a long
        `timeout` in Client()."""
        return json.loads(self.request("POST", "/api/clips?" + urlencode({"event": event, "title": title}), data))["name"]

    def update(self, data: bytes) -> str:
        """Put a new firmware in the robot, from the bytes of its file; the version it runs then.
        It takes half a minute, or some if the robot goes back to the old one: it needs a
        longer `timeout` in Client(), such as 300."""
        return json.loads(self.request("POST", "/api/firmware", data))["version"]

    def preview(self, jpeg: bytes) -> None:
        """Show what a camera sees in a corner of the page. The picture does not leave this
        computer: a Studio on another one does not get it."""
        if self.here:
            self.request("POST", "/api/preview", jpeg)

    def wait(self, seconds: float = 10.0) -> bool:
        """Whether the Studio answers within that time."""
        until = time.monotonic() + seconds
        while True:
            try:
                self.state()
                return True
            except OSError:
                if time.monotonic() >= until:
                    return False
                time.sleep(0.2)

    def ready(self, seconds: float = 5.0) -> bool:
        """For a program that starts: whether the Studio is there for it. If not, it prints why."""
        where = f"http://{self.host}:{self.port}"
        try:
            if self.wait(seconds):
                return True
            print(f"no Studio at {where}: start it first (python 3.Software/studio/studio.py)")
        except StudioError as e:
            print(f"the Studio at {where}: {e} (--key)")
        return False

    def close(self) -> None:
        with self.lock:
            if self.connection is not None:
                self.connection.close()
                self.connection = None


# ----------------------------------------------- programs the Studio starts (apps.py)


def say(note: str) -> None:
    """Tell the page how it goes: one of its words (web/js/i18n.js), or any text."""
    print(f"@{note}", flush=True)


def leash() -> threading.Event:
    """An event that is set when the Studio wants this program to end, or is gone itself:
    then it closes the program's input."""
    ended = threading.Event()

    def watch():
        # Straight from the pipe: a thread inside the buffer's lock crashes Python when a
        # program ends by itself.
        pipe = sys.stdin.buffer.raw
        try:
            while pipe.read(1024):
                pass
        except (OSError, ValueError):
            pass
        ended.set()

    threading.Thread(target=watch, daemon=True).start()
    return ended
