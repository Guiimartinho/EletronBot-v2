"""Shared setup for the webcam-follow tests.

The app's modules are imported from the folder above (and the model
fetcher from models/). Synthetic frames use the emulator's drawing of a
person, which both detectors find.
"""
import os
import sys

import cv2
import numpy as np
import pytest

APP_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
for path in (APP_DIR, os.path.join(APP_DIR, "models")):
    if path not in sys.path:
        sys.path.insert(0, path)

from detector import HaarDetector, YuNetDetector, find_model  # noqa: E402
from sim import draw_person  # noqa: E402


def _scene(cx=320, cy=240, s=40, size=(640, 480), face=True):
    """A plain wall, with a person whose face is centred at (cx, cy)."""
    w, h = size
    img = np.full((h, w, 3), (180, 175, 165), np.uint8)
    if face:
        draw_person(img, cx, cy, s)
    return img


@pytest.fixture
def scene():
    return _scene


@pytest.fixture(scope="session")
def yunet_model():
    """The YuNet model's path, if it was fetched (models/fetch.py)."""
    return find_model()


@pytest.fixture(scope="session")
def any_detector(yunet_model):
    """YuNet when its model is there, else the Haar cascade, else skip."""
    if yunet_model is not None and hasattr(cv2, "FaceDetectorYN"):
        return YuNetDetector(yunet_model)
    if hasattr(cv2, "CascadeClassifier"):
        return HaarDetector()
    pytest.skip("no face detector: fetch YuNet or install opencv-contrib-python")
