"""The face tracker: the detector every few frames, a visual tracker between."""
import types

import cv2
import numpy as np
import pytest

import tracker as tr
from detector import Face
from tracker import (FaceTracker, OpenCvTracker, TemplateTracker, available_trackers,
                     make_visual_tracker, opencv_tracker_factory)

FACE = Face.from_box(100, 100, 50, 50)
FRAME = np.zeros((10, 10, 3), np.uint8)


class ScriptedDetector:
    """Gives the listed answers, one per call, then None."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = 0

    def detect(self, frame):
        self.calls += 1
        return self.answers.pop(0) if self.answers else None


class ScriptedVisual:
    """A visual tracker that keeps the box it was given, or loses it."""

    def __init__(self, ok=True):
        self.ok = ok
        self.box = None

    def init(self, frame, box):
        self.box = box

    def update(self, frame):
        return self.ok, self.box


def test_detects_every_n_frames_and_tracks_between():
    det = ScriptedDetector([FACE] * 10)
    ft = FaceTracker(det, ScriptedVisual(), detect_every=5)
    sources = [ft.update(FRAME) and ft.source for _ in range(11)]
    assert sources == ["detect", "track", "track", "track", "track"] * 2 + ["detect"]
    assert det.calls == ft.detections == 3


def test_without_a_visual_tracker_the_detector_runs_every_frame():
    det = ScriptedDetector([FACE, None, FACE])
    ft = FaceTracker(det, None, detect_every=5)
    assert [ft.update(FRAME) for _ in range(3)] == [FACE, None, FACE]
    assert det.calls == 3


def test_detector_misses_keep_the_track_until_it_runs_out_of_confirmation():
    ft = FaceTracker(ScriptedDetector([FACE]), ScriptedVisual(), detect_every=2,
                     max_unconfirmed=5)
    found = [ft.update(FRAME) is not None for _ in range(8)]
    assert found == [True] * 6 + [False, False]


def test_a_lost_track_is_dropped_and_the_detector_runs_on_the_next_frame():
    det = ScriptedDetector([FACE, None, FACE])
    ft = FaceTracker(det, ScriptedVisual(ok=False), detect_every=5)
    assert ft.update(FRAME) == FACE
    assert ft.update(FRAME) is None and det.calls == 1
    assert ft.update(FRAME) is None and det.calls == 2
    assert ft.update(FRAME) == FACE and det.calls == 3


def patch_frames(n=20, step=6):
    """A textured patch moving right on a grey frame, and its boxes."""
    rng = np.random.default_rng(1)
    patch = rng.integers(0, 255, (40, 40, 3), dtype=np.uint8)
    frames, boxes = [], []
    for i in range(n):
        img = np.full((240, 320, 3), 128, np.uint8)
        x, y = 40 + i * step, 100 + (i % 3)
        img[y:y + 40, x:x + 40] = patch
        frames.append(img)
        boxes.append((x, y, 40, 40))
    return frames, boxes


def test_template_tracker_follows_a_moving_patch():
    frames, boxes = patch_frames()
    t = TemplateTracker()
    t.init(frames[0], boxes[0])
    for frame, box in zip(frames[1:], boxes[1:]):
        ok, got = t.update(frame)
        assert ok and got == box


def test_template_tracker_loses_a_patch_that_is_gone():
    frames, boxes = patch_frames()
    t = TemplateTracker()
    t.init(frames[0], boxes[0])
    noise = np.random.default_rng(2).integers(0, 255, frames[0].shape, dtype=np.uint8)
    ok, box = t.update(noise)
    assert not ok and box == boxes[0]


def test_template_tracker_at_the_image_edges():
    frames, _ = patch_frames()
    t = TemplateTracker()
    t.init(frames[0], (-10, -10, 3, 3))     # almost all outside: nothing to follow
    assert t.update(frames[0]) == (False, None)
    t.init(frames[0], (300, 200, 40, 40))   # clipped to the image
    assert t.box == (300, 200, 20, 40)
    t.box = (0, 0, 400, 300)                # bigger than the frame: cannot search
    assert t.update(frames[0])[0] is False


def test_make_visual_tracker_kinds():
    assert make_visual_tracker("none") is None
    assert isinstance(make_visual_tracker("template"), TemplateTracker)
    assert isinstance(make_visual_tracker(None), (TemplateTracker, OpenCvTracker))
    with pytest.raises(ValueError):
        make_visual_tracker("boosting")
    assert available_trackers()[-1] == "template"


def test_auto_prefers_csrt_then_kcf_then_the_template(monkeypatch):
    monkeypatch.setattr(tr, "opencv_tracker_factory", lambda kind: None)
    assert isinstance(make_visual_tracker("auto"), TemplateTracker)
    with pytest.raises(RuntimeError, match="contrib"):
        make_visual_tracker("csrt")

    def kcf():
        return "a KCF tracker"

    monkeypatch.setattr(tr, "opencv_tracker_factory", lambda kind: kcf if kind == "kcf" else None)
    auto = make_visual_tracker("auto")
    assert isinstance(auto, OpenCvTracker) and auto.create is kcf
    assert make_visual_tracker("kcf").create is kcf


def test_factory_finds_the_older_opencv_names(monkeypatch):
    def made():
        return "tracker"

    monkeypatch.delattr(cv2, "TrackerKCF", raising=False)
    monkeypatch.setattr(cv2, "TrackerKCF_create", made, raising=False)
    assert opencv_tracker_factory("kcf") is made
    monkeypatch.delattr(cv2, "TrackerKCF_create")
    monkeypatch.setattr(cv2, "legacy", types.SimpleNamespace(TrackerKCF_create=made), raising=False)
    assert opencv_tracker_factory("kcf") is made
    monkeypatch.setattr(cv2, "legacy", types.SimpleNamespace(), raising=False)
    assert opencv_tracker_factory("kcf") is None


@pytest.mark.parametrize("kind", ["csrt", "kcf", "mil"])
def test_opencv_trackers_follow_a_drawn_face(kind, scene):
    if opencv_tracker_factory(kind) is None:
        pytest.skip(f"this OpenCV build has no {kind.upper()} tracker")
    t = make_visual_tracker(kind)
    xs = list(range(200, 420, 10))
    t.init(scene(xs[0], 240), Face(xs[0], 232, 80, 100).box)
    for x in xs[1:]:
        ok, box = t.update(scene(x, 240))
        assert ok
    assert abs(box[0] + box[2] / 2 - xs[-1]) < 15


def test_follows_a_drawn_face_between_detections(any_detector, scene):
    ft = FaceTracker(any_detector, TemplateTracker(), detect_every=5)
    xs = range(200, 440, 8)
    for x in xs:
        face = ft.update(scene(x, 240))
        assert face is not None and abs(face.cx - x) < 12
    assert ft.detections == 6
