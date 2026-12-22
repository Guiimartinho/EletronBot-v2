"""The virtual camera: vertical re-centering, and the frames it sends."""
import sys
import types

import numpy as np
import pytest

from detector import Face
from main import Step
from vcam import Recenter, VCam, shift_vertical


def test_shift_moves_the_picture():
    img = np.zeros((100, 50, 3), np.uint8)
    img[40] = 255
    down, up = shift_vertical(img, 10), shift_vertical(img, -10)
    assert down[50].all() and not down[40].any()
    assert up[30].all()
    assert shift_vertical(img, 0) is img


def test_recenter_is_smooth_limited_and_returns():
    r = Recenter(smoothing=0.5, max_shift=0.25)
    assert r.update(200, 480) == pytest.approx(20.0)      # half way to 40
    for _ in range(60):
        r.update(0, 480)
    assert r.shift == pytest.approx(120.0)                # a quarter of the height
    for _ in range(60):
        r.update(None, 480)
    assert abs(r.shift) < 1e-6


@pytest.fixture
def sent(monkeypatch):
    """A stand-in pyvirtualcam that keeps the frames sent."""
    frames = []

    class Camera:
        def __init__(self, width, height, fps):
            self.size = (width, height, fps)
            self.device = "/dev/video9"
            self.closed = False

        def send(self, frame):
            frames.append(frame)

        def sleep_until_next_frame(self):
            pass

        def close(self):
            self.closed = True

    monkeypatch.setitem(sys.modules, "pyvirtualcam", types.SimpleNamespace(Camera=Camera))
    return frames


def test_sends_rgb_frames_recentred(sent):
    vc = VCam(64, 48, 30)
    frame = np.zeros((48, 64, 3), np.uint8)
    frame[..., 0] = 255                                   # blue, in BGR
    assert vc.push(Step(0.0, frame, Face(32, 10, 8, 8), "detect", 0.0, 0.0, None, ""))
    out = sent[0]
    assert out.shape == (48, 64, 3) and vc.cam.size == (64, 48, 30)
    assert out[..., 2].max() == 255 and out[..., 0].max() == 0
    assert not out[:2].any() and out[2:].any()             # moved down: face above centre
    vc.close()
    assert vc.cam.closed


def test_without_recentering_the_frame_is_unchanged(sent):
    vc = VCam(64, 48, 30, recenter=False)
    frame = np.random.default_rng(0).integers(0, 255, (48, 64, 3), dtype=np.uint8)
    vc.push(Step(0.0, frame, Face(32, 0, 8, 8), "detect", 0.0, 0.0, None, ""))
    assert (sent[0] == frame[..., ::-1]).all()


def test_the_app_sends_every_frame_to_the_virtual_camera(sent, any_detector, capsys):
    import main
    assert main.main(["--sim", "--frames", "4"]) == 0
    assert len(sent) == 4 and sent[0].shape == (480, 640, 3)
    # Which device to pick in the meeting app, as the backend names it.
    assert "select '/dev/video9'" in capsys.readouterr().out
