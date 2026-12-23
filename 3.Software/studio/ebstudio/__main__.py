"""Start the Studio: python -m ebstudio, or python studio.py in the folder above."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
import webbrowser
from pathlib import Path

from aiohttp import web

from . import __version__
from .apps import Apps
from .door import Door, listen
from .engine import WHERE, Engine
from .moves import Library
from .server import Studio

PORT = 8023                 # the robot's USB product ID is 0x8023
OWN = Path(__file__).resolve().parents[1] / "my-moves"


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="studio.py", description="ElectronBot Studio: drive the robot from the browser.")
    parser.add_argument("--robot", default=None, metavar="WHERE",
                        help="auto (the robot on USB, or else an emulated one: the default), usb, usb:VVVV:PPPP or "
                             "loopback (emulated)")
    parser.add_argument("--port", type=int, default=PORT, help=f"default {PORT}, or the next free one")
    parser.add_argument("--lan", action="store_true",
                        help="let other devices on the network in from the start, with the key it prints (the page can, too)")
    parser.add_argument("--key", default=os.environ.get("EBSTUDIO_KEY"), help="the key for other devices: this one, not a new one")
    parser.add_argument("--address", default=os.environ.get("EBSTUDIO_ADDRESS", ""), metavar="HOST:PORT",
                        help="where other devices find it, if not at this computer's own address (in a container)")
    parser.add_argument("--moves", type=Path, default=OWN, metavar="FOLDER", help="where your moves are saved, and what you write for the modes")
    parser.add_argument("--sdk", default=None, metavar="PATH", help="the host SDK's library, or its folder")
    parser.add_argument("--no-browser", action="store_true", help="do not open the page")
    parser.add_argument("--version", action="version", version=f"ElectronBot Studio {__version__}")
    args = parser.parse_args(argv)
    if args.robot is not None and not WHERE.fullmatch(args.robot):
        parser.error(f"--robot: no such robot: {args.robot}")
    return args


def quietly(loop: asyncio.AbstractEventLoop, context: dict) -> None:
    """A page that goes away in the middle of something is not an error to print about; on
    Windows, asyncio does."""
    if not isinstance(context.get("exception"), (ConnectionResetError, ConnectionAbortedError)):
        loop.default_exception_handler(context)


async def serve(args: argparse.Namespace, ready=None) -> None:
    asyncio.get_running_loop().set_exception_handler(quietly)
    engine = Engine(args.robot, args.sdk)
    try:
        sock = listen("127.0.0.1", args.port)
    except OSError as e:
        raise SystemExit(f"{e}: choose another with --port") from None
    port = sock.getsockname()[1]
    door = Door(port, args.key, outside=args.address, always=args.lan)
    studio = Studio(engine, Library(args.moves), door, Apps(settings=args.moves / "modes.conf"))
    door.runner = runner = web.AppRunner(studio.app(), access_log=None)
    await runner.setup()
    await web.SockSite(runner, sock).start()
    engine.start()
    url = f"http://127.0.0.1:{port}/"
    studio.apps.url = url
    print(f"ElectronBot Studio {__version__}: {url}")
    if args.lan:
        try:
            await door.open()
            print(f"From another device on this network: {door.url}")
        except ValueError as e:
            print(f"No other device can come in: {e}")
    print("Ctrl+C stops it.", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        await (ready(url, studio) if ready else asyncio.Event().wait())
    finally:
        await asyncio.get_running_loop().run_in_executor(None, engine.stop)
        await runner.cleanup()


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = parse(argv)
    try:
        asyncio.run(serve(args))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
