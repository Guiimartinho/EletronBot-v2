"""Face tracking: the detector every few frames, a visual tracker in between.

Detection alone gives a box that jumps from frame to frame, and the detector
is the slow part of the loop. A visual tracker follows the face smoothly
from one frame to the next but slowly drifts. Running the detector every
`detect_every` frames and the tracker on the frames between keeps the
smoothness and corrects the drift.

Visual trackers:
  - csrt, kcf: OpenCV's, in the contrib build (opencv-contrib-python).
  - mil: OpenCV's, in every build since 4.5.1.
  - template: this module's, a normalised cross-correlation search around
    the last position. Works with any OpenCV build.
"""
import math

import cv2

from detector import Face

OPENCV_TRACKERS = {"csrt": "TrackerCSRT", "kcf": "TrackerKCF", "mil": "TrackerMIL"}


def _clip_box(box, shape):
    """The part of an (x, y, w, h) box inside an image of the given shape."""
    h_img, w_img = shape[:2]
    x, y, w, h = (int(round(v)) for v in box)
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(w_img, x + w), min(h_img, y + h)
    return x0, y0, max(0, x1 - x0), max(0, y1 - y0)


class TemplateTracker:
    """Follows an image patch by template matching in a window around it."""

    def __init__(self, search=0.75, min_score=0.5):
        self.search = search        # window margin on each side, in patch sizes
        self.min_score = min_score  # weakest match still taken as the patch
        self.template = None
        self.box = None

    def init(self, frame, box):
        x, y, w, h = _clip_box(box, frame.shape)
        if w < 4 or h < 4:
            self.template = None
            return
        self.template = cv2.cvtColor(frame[y:y + h, x:x + w], cv2.COLOR_BGR2GRAY)
        self.box = (x, y, w, h)

    def update(self, frame):
        if self.template is None:
            return False, self.box
        x, y, w, h = self.box
        mx, my = int(w * self.search), int(h * self.search)
        x0, y0, sw, sh = _clip_box((x - mx, y - my, w + 2 * mx, h + 2 * my), frame.shape)
        if sw < w or sh < h:
            return False, self.box
        window = cv2.cvtColor(frame[y0:y0 + sh, x0:x0 + sw], cv2.COLOR_BGR2GRAY)
        _, score, _, (bx, by) = cv2.minMaxLoc(
            cv2.matchTemplate(window, self.template, cv2.TM_CCOEFF_NORMED))
        if not math.isfinite(score) or score < self.min_score:
            return False, self.box
        self.box = (x0 + bx, y0 + by, w, h)
        return True, self.box


class OpenCvTracker:
    """One of OpenCV's trackers (CSRT, KCF, MIL), made anew at every init."""

    def __init__(self, create):
        self.create = create
        self.tracker = None

    def init(self, frame, box):
        self.tracker = self.create()
        self.tracker.init(frame, tuple(int(round(v)) for v in box))

    def update(self, frame):
        ok, box = self.tracker.update(frame)
        return bool(ok), tuple(float(v) for v in box)


def opencv_tracker_factory(kind):
    """The constructor of an OpenCV tracker, or None if this build lacks it."""
    name = OPENCV_TRACKERS[kind]
    cls = getattr(cv2, name, None)
    if cls is not None and hasattr(cls, "create"):
        return cls.create
    for module in (cv2, getattr(cv2, "legacy", None)):
        create = getattr(module, name + "_create", None) if module is not None else None
        if create is not None:
            return create
    return None


def available_trackers():
    return [k for k in OPENCV_TRACKERS if opencv_tracker_factory(k)] + ["template"]


def make_visual_tracker(kind="auto"):
    """auto: CSRT, else KCF, else the template tracker. none: no tracker."""
    kind = (kind or "auto").lower()
    if kind == "none":
        return None
    if kind == "template":
        return TemplateTracker()
    if kind == "auto":
        for k in ("csrt", "kcf"):
            create = opencv_tracker_factory(k)
            if create is not None:
                return OpenCvTracker(create)
        return TemplateTracker()
    if kind in OPENCV_TRACKERS:
        create = opencv_tracker_factory(kind)
        if create is None:
            raise RuntimeError(f"OpenCV {cv2.__version__} has no {kind.upper()} tracker: "
                               "install opencv-contrib-python")
        return OpenCvTracker(create)
    raise ValueError(f"unknown tracker kind: {kind!r} "
                     "(use auto, csrt, kcf, mil, template or none)")


class FaceTracker:
    """update(frame) -> the face in this frame, or None.

    `source` says where the last answer came from: "detect", "track" or None.
    """

    def __init__(self, detector, visual=None, detect_every=5, max_unconfirmed=15):
        self.detector = detector
        self.visual = visual
        self.detect_every = max(1, int(detect_every))
        self.max_unconfirmed = max_unconfirmed
        self.face = None
        self.source = None
        self.frame_no = 0
        self.detections = 0     # how many times the detector ran
        self._tracking = False
        self._last_detect = 0   # frame the detector last ran on
        self._confirmed = 0     # frame the detector last saw the face on

    def update(self, frame):
        self.frame_no += 1
        if not self._tracking or self.frame_no - self._last_detect >= self.detect_every:
            self._last_detect = self.frame_no
            self.detections += 1
            face = self.detector.detect(frame)
            if face is not None:
                self._confirmed = self.frame_no
                if self.visual is not None:
                    self.visual.init(frame, face.box)
                    self._tracking = True
                return self._answer(face, "detect")
            # A miss while tracking: the track goes on until it runs out
            # of confirmation (the detector also misses real faces).
        if self._tracking:
            ok, box = self.visual.update(frame)
            if ok and self.frame_no - self._confirmed <= self.max_unconfirmed:
                score = self.face.score if self.face is not None else 1.0
                return self._answer(Face.from_box(*box, score=score), "track")
            self._tracking = False
        return self._answer(None, None)

    def _answer(self, face, source):
        self.face, self.source = face, source
        return face
