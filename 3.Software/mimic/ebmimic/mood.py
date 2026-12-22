"""What somebody's face expresses, as one of the robot's expressions.

The network is the OpenCV Zoo's facial expression recognition (MobileFaceNet, Apache 2.0).
It sees the face straight and at its size; the pose already says where the eyes, the nose
and the mouth are.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .pose import L_EYE, L_MOUTH, NOSE, R_EYE, R_MOUTH, Person

MODEL = "facial_expression_recognition_mobilefacenet_2022july.onnx"
# What the network can say, in its order, as the robot's expressions.
MOODS = ("angry", "disdain", "scared", "happy", "neutral", "sad", "surprised")
# Where it expects the eyes, the nose and the mouth's corners, in 112x112: left to right.
FACE = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655], [70.7299, 92.2041]],
                np.float32)
POINTS = [R_EYE, L_EYE, NOSE, R_MOUTH, L_MOUTH]


class Mood:
    """Call it with every picture; it looks a few times a second, and changes its mind only
    when it is sure for a moment."""

    def __init__(self, path: Path, every: float = 0.2, sure: float = 0.6):
        self.net = cv2.dnn.readNet(str(path))
        self.every, self.sure = every, sure
        self.next = 0.0
        self.shares = np.eye(len(MOODS))[MOODS.index("neutral")]
        self.now = "neutral"

    def probabilities(self, image: np.ndarray, person: Person) -> np.ndarray | None:
        if person.seen[POINTS].min() < 0.4:
            return None
        points = person.image[POINTS].astype(np.float32)
        if np.linalg.norm(points[1] - points[0]) < 12:      # too far away to tell
            return None
        turn, _ = cv2.estimateAffinePartial2D(points, FACE, method=cv2.LMEDS)
        if turn is None:
            return None
        face = cv2.warpAffine(image, turn, (112, 112))
        self.net.setInput(cv2.dnn.blobFromImage(face, 1 / 127.5, mean=(127.5, 127.5, 127.5), swapRB=True))
        out = self.net.forward().ravel().astype(float)
        out = np.exp(out - out.max())
        return out / out.sum()

    def __call__(self, image: np.ndarray, person: Person, t: float) -> str:
        if t < self.next:
            return self.now
        self.next = t + self.every
        shares = self.probabilities(image, person)
        if shares is not None:
            self.shares += 0.35 * (shares - self.shares)
            best = int(np.argmax(self.shares))
            if self.shares[best] > self.sure:
                self.now = MOODS[best]
        return self.now
