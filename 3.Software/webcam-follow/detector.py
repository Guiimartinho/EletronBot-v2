"""Face detectors behind one interface.

  - YuNetDetector: OpenCV's YuNet network (cv2.FaceDetectorYN, OpenCV 4.8 or
    later). Robust to angle and light, a few milliseconds per frame. Needs a
    230 KB model file: `python models/fetch.py` downloads it.
  - HaarDetector: OpenCV's Haar cascade. No extra file, less robust. From
    OpenCV 5 on it is only in the contrib build (opencv-contrib-python).

detect(frame) returns the largest face as a Face, in pixels, or None.

The YuNet model is looked for, in order, in the folder given to
make_detector(), in $WEBCAM_FOLLOW_MODELS, and in models/ next to this file.
"""
import os
from typing import NamedTuple

import cv2

APP_DIR = os.path.dirname(os.path.abspath(__file__))
YUNET_MODEL = "face_detection_yunet_2026may.onnx"
MODELS_ENV = "WEBCAM_FOLLOW_MODELS"


class Face(NamedTuple):
    """A face: its centre and size in pixels, and the detector's confidence."""
    cx: float
    cy: float
    w: float
    h: float
    score: float = 1.0

    @classmethod
    def from_box(cls, x, y, w, h, score=1.0):
        # Plain floats: detectors give numpy scalars, which JSON cannot store.
        x, y, w, h = float(x), float(y), float(w), float(h)
        return cls(x + w / 2.0, y + h / 2.0, w, h, float(score))

    @property
    def box(self):
        """(x, y, w, h) with (x, y) the top-left corner, in whole pixels."""
        return (int(round(self.cx - self.w / 2.0)), int(round(self.cy - self.h / 2.0)),
                int(round(self.w)), int(round(self.h)))


def largest(faces):
    """The biggest of a list of faces, or None for an empty list."""
    return max(faces, key=lambda f: f.w * f.h) if faces else None


def model_dirs(models_dir=None):
    """The folders searched for model files, in order."""
    dirs = [d for d in (models_dir, os.environ.get(MODELS_ENV)) if d]
    return dirs + [os.path.join(APP_DIR, "models")]


def find_model(name=YUNET_MODEL, models_dir=None):
    """The path of a model file, or None if it is in none of model_dirs()."""
    for d in model_dirs(models_dir):
        path = os.path.join(d, name)
        if os.path.isfile(path):
            return path
    return None


def _haar_path():
    data = getattr(cv2, "data", None)
    return os.path.join(getattr(data, "haarcascades", ""), "haarcascade_frontalface_default.xml")


class HaarDetector:
    def __init__(self, min_size=(40, 40), scale_factor=1.2, min_neighbors=5):
        if not hasattr(cv2, "CascadeClassifier"):
            raise RuntimeError(
                f"OpenCV {cv2.__version__} has no Haar detector (OpenCV 5 moved it to the "
                "contrib build): install opencv-contrib-python, or use YuNet "
                "(python models/fetch.py)")
        path = _haar_path()
        self.cascade = cv2.CascadeClassifier(path)
        if self.cascade.empty():
            raise RuntimeError(f"Failed to load the Haar cascade: {path}")
        self.min_size = min_size
        self.scale_factor = scale_factor
        self.min_neighbors = min_neighbors

    def detect(self, frame):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        boxes = self.cascade.detectMultiScale(
            gray, self.scale_factor, self.min_neighbors, minSize=self.min_size)
        return largest([Face.from_box(*b) for b in boxes])


class YuNetDetector:
    """YuNet runs on a copy of the frame at most `input_width` pixels wide:
    the robot's camera gives 640x480, and faces stay well above the
    network's 10-pixel minimum at half that size."""

    def __init__(self, model_path, score_threshold=0.6, nms_threshold=0.3, input_width=320):
        if not hasattr(cv2, "FaceDetectorYN"):
            raise RuntimeError(f"OpenCV {cv2.__version__} has no YuNet (cv2.FaceDetectorYN): "
                               "use OpenCV 4.8 or later")
        if not os.path.isfile(model_path):
            raise FileNotFoundError(f"YuNet model not found: {model_path}")
        self.net = cv2.FaceDetectorYN.create(model_path, "", (input_width, input_width),
                                             score_threshold, nms_threshold)
        self.input_width = input_width
        self._size = None

    def detect(self, frame):
        h, w = frame.shape[:2]
        scale = min(1.0, self.input_width / w)
        if scale < 1.0:
            frame = cv2.resize(frame, (round(w * scale), round(h * scale)),
                               interpolation=cv2.INTER_AREA)
        size = (frame.shape[1], frame.shape[0])
        if size != self._size:
            self.net.setInputSize(size)
            self._size = size
        _, faces = self.net.detect(frame)
        if faces is None:
            return None
        return largest([Face.from_box(f[0] / scale, f[1] / scale, f[2] / scale, f[3] / scale,
                                      f[14]) for f in faces])


def make_detector(kind="auto", models_dir=None):
    """auto: YuNet when its model is found, the Haar cascade otherwise."""
    kind = (kind or "auto").lower()
    if kind == "yunet":
        model = find_model(YUNET_MODEL, models_dir)
        if model is None:
            raise FileNotFoundError(
                f"YuNet model {YUNET_MODEL} not found in {model_dirs(models_dir)}: "
                "run python models/fetch.py")
        return YuNetDetector(model)
    if kind == "haar":
        return HaarDetector()
    if kind == "auto":
        model = find_model(YUNET_MODEL, models_dir)
        if model is not None and hasattr(cv2, "FaceDetectorYN"):
            return YuNetDetector(model)
        if hasattr(cv2, "CascadeClassifier"):
            return HaarDetector()
        raise RuntimeError("No face detector: run python models/fetch.py for YuNet, "
                           "or install opencv-contrib-python for the Haar cascade")
    raise ValueError(f"unknown detector kind: {kind!r} (use 'auto', 'yunet' or 'haar')")
