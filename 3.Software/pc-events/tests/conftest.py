"""Shared setup for the tests: the package on the path."""
import sys
from pathlib import Path

EVENTS = Path(__file__).resolve().parents[1]
if str(EVENTS) not in sys.path:
    sys.path.insert(0, str(EVENTS))

import ebevents.__main__  # noqa: E402,F401  (it puts the Studio's client on the path)
