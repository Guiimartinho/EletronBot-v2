"""The program: watches the computer, and tells the Studio what the robot does about it."""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE.parent / "studio"))

from ebstudio.client import URL, Client, StudioError, leash, say  # noqa: E402

from . import sources  # noqa: E402
from .react import Reactor  # noqa: E402

NAMES = ("presence", "music", "notifications", "clock", "load", "battery")


def make(names, args) -> dict:
    """The sources asked for that this computer has, by their names."""
    kinds = {"presence": lambda: sources.Presence(args.away), "music": sources.Music, "notifications": sources.Notifications,
             "clock": sources.Clock, "load": sources.Load, "battery": sources.Battery,
             "calendar": lambda: sources.Calendar(args.calendar)}
    out = {}
    for name in [*names, *(["calendar"] if args.calendar else [])]:
        try:
            out[name] = kinds[name]()
        except (sources.Unavailable, OSError, ValueError) as e:
            print(f"{name}: {e}", flush=True)
    return out


def watch(watched, react, ended: threading.Event, clock=time.monotonic) -> None:
    """Ask each source when its time comes, until the end."""
    watched = list(watched)
    due = [0.0] * len(watched)
    while not ended.wait(0.01):
        now = clock()
        for i, source in enumerate(watched):
            if now < due[i]:
                continue
            due[i] = now + source.every
            try:
                events = source()
            except (sources.Unavailable, RuntimeError, ValueError, OSError) as e:
                if isinstance(e, ConnectionError):
                    raise
                print(f"{type(source).__name__}: {e}", flush=True)
                due[i] = now + 60                       # perhaps later
                continue
            for event in events:
                react(event)


def parse(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="events.py", description="The robot reacts to what happens on the computer.")
    parser.add_argument("--sources", default=",".join(NAMES), help=f"what to watch, with commas ({', '.join(NAMES)})")
    parser.add_argument("--away", type=float, default=5.0, metavar="MINUTES", help="it sleeps after so long without you (5)")
    parser.add_argument("--calendar", default=os.environ.get("EB_CALENDAR"), metavar="FILE|URL",
                        help="tell of the meetings in this .ics calendar (or in the variable EB_CALENDAR)")
    parser.add_argument("--language", choices=("pt", "en"), default="pt")
    parser.add_argument("--studio", default=None, metavar="URL",
                        help=f"the Studio's address (EBSTUDIO_URL, or else {URL}); as its page shows it, if it is on another computer")
    parser.add_argument("--key", default=None, help="the key of a Studio on another computer, if it is not in its address")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)     # started by the Studio
    args = parser.parse_args(argv)
    args.sources = [s for s in args.sources.split(",") if s]
    unknown = [s for s in args.sources if s not in NAMES]
    if unknown:
        parser.error(f"no such source: {', '.join(unknown)}")
    return args


def main(argv=None) -> int:
    args = parse(argv)
    ended = leash() if args.child else threading.Event()
    studio = Client(args.studio, args.key)
    if not studio.ready():
        return 2
    watched = make(args.sources, args)
    if not watched:
        say("nothing_to_watch")
        return 1
    say("no_calendar" if args.calendar and "calendar" not in watched else "watching")
    react = Reactor(studio, args.language, tell=say)
    try:
        watch(watched.values(), react, ended)
    except KeyboardInterrupt:
        pass
    except (ConnectionError, StudioError) as e:
        print(f"the Studio is gone: {e}")
        return 1
    finally:
        try:
            if react.asleep or react.dancing:
                studio.call("center")
                studio.call("face", expression="neutral")
        except (OSError, StudioError):
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
