"""Shared setup for the Studio's tests: its package on the path, an engine whose clock the
test moves by hand, and the robot that the SDK emulates."""
import sys
from pathlib import Path

import pytest

STUDIO = Path(__file__).resolve().parents[1]
if str(STUDIO) not in sys.path:
    sys.path.insert(0, str(STUDIO))

from ebstudio.engine import FPS, Engine  # noqa: E402
from ebstudio.link import PythonLink, SdkLink, sdk_library  # noqa: E402


class Bench:
    """An engine on an emulated robot, one tick at a time."""

    def __init__(self, link=None, **kw):
        self.now = 100.0
        self.link = link or PythonLink()
        self.engine = Engine("loopback", clock=lambda: self.now, opener=lambda where, library: self.link, seed=1, **kw)
        self.run(ticks=2)

    def run(self, seconds: float = 0.0, ticks: int = 0):
        for _ in range(ticks or max(1, round(seconds * FPS))):
            self.engine.tick(self.now)
            self.now += 1 / FPS
        return self.engine.state()


@pytest.fixture
def bench():
    return Bench()


@pytest.fixture
def new_bench():
    return Bench


@pytest.fixture
def robot():
    """The one the SDK emulates."""
    if sdk_library() is None:
        pytest.skip("the SDK library is not built")
    robot = SdkLink("loopback")
    yield robot
    robot.close()
