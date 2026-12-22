#!/usr/bin/env python3
"""Run a command, with the robot waiting for its end: it celebrates if all went well, and is
sad if not.

    python run.py pytest -q
    python run.py -- make -j8

The command runs as always, and this ends with its exit code. Without the Studio, only that.
"""

import subprocess
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "studio"), str(Path(__file__).resolve().parent)]

from ebevents.react import Reactor  # noqa: E402
from ebstudio.client import Client, StudioError  # noqa: E402


def main(argv=None) -> int:
    command = list(sys.argv[1:] if argv is None else argv)
    language = "pt"
    while command and command[0].startswith("--"):
        option = command.pop(0)
        if option == "--":
            break
        if option in ("--pt", "--en"):
            language = option[2:]
        else:
            print(__doc__)
            return 2
    if not command:
        print(__doc__)
        return 2

    def tell(what, *args) -> None:
        try:
            what(*args)
        except (OSError, StudioError):
            pass                                        # the command matters, not the robot

    robot = Reactor(Client(timeout=2), language)
    tell(robot.started)
    start = time.monotonic()
    try:
        code = subprocess.run(command, shell=sys.platform == "win32").returncode
    except FileNotFoundError:
        print(f"no such command: {command[0]}")
        code = 127
    except KeyboardInterrupt:
        code = 130
    tell(robot.finished, Path(command[0]).stem, code, time.monotonic() - start)
    return code


if __name__ == "__main__":
    sys.exit(main())
