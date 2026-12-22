"""Where a person's body is, in an image: 33 points, on the image and in metres.

Two networks of Google's MediaPipe, as the OpenCV Zoo publishes them (Apache 2.0), run by
OpenCV on the processor:

* the person detector finds somebody, and says how they are turned in the picture;
* the pose network, on that part of the picture, gives the points.

The second one also says where to look in the next picture, so the first one only runs when
nobody was there. models.py downloads both.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np

DETECTOR = "person_detection_mediapipe_2023mar.onnx"
LANDMARKS = "pose_estimation_mediapipe_2023mar.onnx"

# The points, as MediaPipe numbers them. Left and right are the person's own.
NOSE, L_EYE, R_EYE, L_EAR, R_EAR, L_MOUTH, R_MOUTH = 0, 2, 5, 7, 8, 9, 10
L_SHOULDER, R_SHOULDER, L_ELBOW, R_ELBOW, L_WRIST, R_WRIST = 11, 12, 13, 14, 15, 16
L_HIP, R_HIP = 23, 24
POINTS = 33
BONES = ((L_SHOULDER, R_SHOULDER), (L_SHOULDER, L_ELBOW), (L_ELBOW, L_WRIST), (R_SHOULDER, R_ELBOW),
         (R_ELBOW, R_WRIST), (L_SHOULDER, L_HIP), (R_SHOULDER, R_HIP), (L_HIP, R_HIP))


class Region(NamedTuple):
    """A square of the image, maybe turned: the part with a person."""

    x: float
    y: float
    size: float
    angle: float        # radians, clockwise in the image; 0: the person is upright


class Person(NamedTuple):
    image: np.ndarray       # (33, 2): pixels
    world: np.ndarray       # (33, 3): metres from between the hips; right in the image, down, away
    seen: np.ndarray        # (33,): 0 to 1, whether each point is in the picture and visible
    score: float


def _sigmoid(x):
    return 1 / (1 + np.exp(-np.clip(x, -60, 60)))


def region(center, top) -> Region:
    """The square around a person, from the point between the hips and one over the head as
    far as the farthest part of the body."""
    dx, dy = float(top[0] - center[0]), float(top[1] - center[1])
    return Region(float(center[0]), float(center[1]), 2.5 * math.hypot(dx, dy), math.atan2(dx, -dy))


def _anchors() -> np.ndarray:
    """The detector's 2254 reference points: its three grids over the 224x224 input."""
    out = []
    for cells, each in ((28, 2), (14, 2), (7, 6)):
        at = (np.arange(cells) + 0.5) / cells
        y, x = np.meshgrid(at, at, indexing="ij")
        out.append(np.repeat(np.stack([x, y], -1).reshape(-1, 2), each, axis=0))
    return np.concatenate(out).astype(np.float32)


class Detector:
    SIDE = 224

    def __init__(self, path: Path, threshold: float = 0.5):
        self.net = cv2.dnn.readNet(str(path))
        self.outputs = self.net.getUnconnectedOutLayersNames()
        self.anchors = _anchors()
        self.threshold = threshold

    def find(self, image: np.ndarray) -> Region | None:
        """Where the person is: with several, the largest one it is sure of."""
        h, w = image.shape[:2]
        scale = self.SIDE / max(h, w)
        small = cv2.resize(image, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
        padded = np.zeros((self.SIDE, self.SIDE, 3), np.uint8)
        padded[:small.shape[0], :small.shape[1]] = small
        self.net.setInput(cv2.dnn.blobFromImage(padded, 1 / 127.5, mean=(127.5, 127.5, 127.5), swapRB=True))
        boxes, scores = sorted((o.reshape(len(self.anchors), -1) for o in self.net.forward(self.outputs)),
                               key=lambda o: -o.shape[1])
        score = _sigmoid(scores[:, 0])
        # Points 0 and 1 of each box: between the hips, and as far as the body reaches.
        points = (boxes[:, 4:8].reshape(-1, 2, 2) / self.SIDE + self.anchors[:, None]) * self.SIDE / scale
        reach = np.linalg.norm(points[:, 1] - points[:, 0], axis=1)
        sure = score > self.threshold
        if not sure.any():
            return None
        best = int(np.argmax(np.where(sure, score * reach, -1)))
        return region(*points[best])


class Landmarks:
    SIDE = 256

    def __init__(self, path: Path):
        self.net = cv2.dnn.readNet(str(path))
        # The points, whether there is a person, and the points in metres. The masks are not used.
        self.outputs = ["Identity", "Identity_1", "Identity_4"]

    def find(self, image: np.ndarray, where: Region) -> tuple[Person, Region]:
        """(the person in that part of the image, where to look in the next image)."""
        c, s = math.cos(where.angle), math.sin(where.angle)
        k = where.size / self.SIDE
        # From the network's square to the image.
        back = np.array([[k * c, -k * s, where.x - where.size / 2 * (c - s)],
                         [k * s, k * c, where.y - where.size / 2 * (s + c)]])
        crop = cv2.warpAffine(image, back, (self.SIDE, self.SIDE), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        self.net.setInput((cv2.cvtColor(crop, cv2.COLOR_BGR2RGB).astype(np.float32) / 255)[None])
        points, score, world = (o.ravel() for o in self.net.forward(self.outputs))
        points = points.reshape(-1, 5)
        flat = points[:, :2] @ back[:, :2].T + back[:, 2]
        metres = world.reshape(-1, 3)[:POINTS].astype(float)
        metres[:, :2] = metres[:, :2] @ np.array([[c, s], [-s, c]])         # upright as the image is
        seen = (_sigmoid(points[:, 3]) * _sigmoid(points[:, 4]))[:POINTS]
        person = Person(flat[:POINTS].astype(float), metres, seen.astype(float), float(score[0]))
        return person, region(flat[33], flat[34])


class Tracker:
    """The person in each picture of a camera."""

    def __init__(self, models: Path, sure: float = 0.55):
        self.detector = Detector(Path(models) / DETECTOR)
        self.landmarks = Landmarks(Path(models) / LANDMARKS)
        self.sure = sure
        self.where: Region | None = None
        self.searches = 0

    def __call__(self, image: np.ndarray) -> Person | None:
        for fresh in ((False, True) if self.where is not None else (True,)):
            if fresh:
                self.searches += 1
                self.where = self.detector.find(image)
                if self.where is None:
                    return None
            person, following = self.landmarks.find(image, self.where)
            if person.score >= self.sure:
                self.where = following
                return person
        self.where = None
        return None


def draw(image: np.ndarray, person: Person) -> None:
    """The bones that the robot follows, over the image."""
    for a, b in BONES:
        if min(person.seen[a], person.seen[b]) > 0.4:
            cv2.line(image, *(tuple(int(round(v)) for v in person.image[i]) for i in (a, b)), (255, 214, 95), 3, cv2.LINE_AA)
    for i in (NOSE, L_EAR, R_EAR, L_SHOULDER, R_SHOULDER, L_ELBOW, R_ELBOW, L_WRIST, R_WRIST):
        if person.seen[i] > 0.4:
            cv2.circle(image, tuple(int(round(v)) for v in person.image[i]), 4, (255, 255, 255), -1, cv2.LINE_AA)
