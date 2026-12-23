"""The program: puts the robot in Home Assistant, and does what it asks."""

from __future__ import annotations

import argparse
import getpass
import os
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE.parent / "studio"))

from ebstudio.client import URL, Client, StudioError, leash, say  # noqa: E402

from .bridge import Bridge, Broker, Refused, forget, run  # noqa: E402

BROKER = "homeassistant.local"


def parse(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="home.py", description="The robot in Home Assistant, through an MQTT broker.")
    parser.add_argument("--broker", default=os.environ.get("EB_BROKER") or BROKER, metavar="WHERE",
                        help=f"HOST, HOST:PORT, or mqtts://HOST for an encrypted one (EB_BROKER, or else {BROKER})")
    parser.add_argument("--user", default=os.environ.get("EB_USER"), help="if the broker asks for one (EB_USER). Its password "
                                                                          "is in EB_PASSWORD, or is asked for")
    parser.add_argument("--topic", default="electronbot", help="what its messages begin with; another one for a second robot")
    parser.add_argument("--language", choices=("pt", "en"), default="pt", help="of the names in Home Assistant")
    parser.add_argument("--forget", action="store_true", help="take the robot out of Home Assistant, and end")
    parser.add_argument("--studio", default=None, metavar="URL",
                        help=f"the Studio's address (EBSTUDIO_URL, or else {URL}); as its page shows it, if it is on another computer")
    parser.add_argument("--key", default=None, help="the key of a Studio on another computer, if it is not in its address")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)     # started by the Studio
    args = parser.parse_args(argv)
    if not args.topic or set(args.topic) - set("abcdefghijklmnopqrstuvwxyz0123456789_"):
        parser.error("--topic: small letters, digits and _ only")
    return args


def main(argv=None) -> int:
    args = parse(argv)
    ended = leash() if args.child else threading.Event()
    password = os.environ.get("EB_PASSWORD")
    if args.user and password is None and not args.child:
        password = getpass.getpass(f"Password of {args.user}: ")
    say("connecting")
    try:
        broker = Broker(args.broker, args.user, password, args.topic)
        broker.open()
    except Refused as e:
        print(f"{args.broker}: {e}")
        say("broker_refused")
        return 1
    except (OSError, ValueError) as e:
        print(f"{args.broker}: {e}")
        say("no_broker")
        return 1
    try:
        if args.forget:
            forget(broker)
            return 0
        run(Bridge(Client(args.studio, args.key), broker, args.language, say), ended)
    except KeyboardInterrupt:
        pass
    except StudioError as e:                            # it is there, and does not let this in
        print(f"the Studio: {e} (--key)")
        return 2
    finally:
        broker.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
