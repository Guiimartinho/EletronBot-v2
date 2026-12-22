"""The host SDK's Python (../../electronbot-sdk/python), which is not a package to install."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[2] / "electronbot-sdk" / "python"


def module(name: str):
    """One of its modules: "electronbot", the binding, or "ebclip", which makes clips."""
    if str(FOLDER) not in sys.path:
        sys.path.append(str(FOLDER))
    return importlib.import_module(name)
