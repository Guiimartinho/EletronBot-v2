"""Shared setup for the tests: the package on the path."""
import sys
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
for folder in (HOME, HOME / "tests"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import ebhome.__main__  # noqa: E402,F401  (it puts the Studio's client on the path)
