"""The robot's face: what its round 240x240 display shows.

FaceRenderer draws the eyes in the style of the original project's
expressions (white shapes on black, legacy/4.CAD-Model/Emoji) and keeps
them alive:

  - they look towards the person,
  - they blink every few seconds,
  - they smile for a moment when someone arrives,
  - with nobody in view they look around, and after a while get sleepy.

StaticFace shows an image file instead. Running this module writes the
neutral face to a file; that is how assets/eyes.jpg is made:

    python face.py assets/eyes.jpg
"""
import math
import os
import random
import sys

import cv2
import numpy as np

APP_DIR = os.path.dirname(os.path.abspath(__file__))
SIZE = 240          # the display: 240x240, round (GC9A01)
EYE_Y = 116         # height of the eye centres
EYE_DX = 46         # half the distance between the eye centres
EYE_R = 34          # eye radius
GAZE_DX = 22        # how far the eyes move (px) for a face at the image's edge
GAZE_DY = 16
GAZE_SMOOTHING = 0.35   # share of the remaining way the eyes move per frame
BLINK_S = 0.18      # one blink, closing and opening again
WHITE = (255, 255, 255)
MOODS = ("neutral", "happy", "sleepy")


def draw_eyes(gaze=(0.0, 0.0), openness=1.0, mood="neutral"):
    """A face as a 240x240 BGR image.

    gaze: where the eyes look, each axis in -1..1 (+x = the display's right,
    +y = down). openness: 1 = open, 0 = closed. mood: one of MOODS.
    """
    if mood not in MOODS:
        raise ValueError(f"unknown mood {mood!r} (use one of {MOODS})")
    img = np.zeros((SIZE, SIZE, 3), np.uint8)
    gx = max(-1.0, min(1.0, gaze[0]))
    gy = max(-1.0, min(1.0, gaze[1]))
    ry = max(2, round(EYE_R * max(0.0, min(1.0, openness))))
    for side in (-1, 1):
        cx = SIZE // 2 + side * EYE_DX + round(gx * GAZE_DX)
        cy = EYE_Y + round(gy * GAZE_DY)
        if mood == "happy":
            # Upturned arcs, as in the original's excited eyes.
            cv2.ellipse(img, (cx, cy + EYE_R // 3), (EYE_R - 4, EYE_R - 8), 0, 180, 360,
                        WHITE, 11, cv2.LINE_AA)
            continue
        cv2.ellipse(img, (cx, cy), (EYE_R, ry), 0, 0, 360, WHITE, -1, cv2.LINE_AA)
        if mood == "sleepy":
            # Heavy lids over the top half of each eye.
            cv2.rectangle(img, (cx - EYE_R - 2, cy - EYE_R - 2), (cx + EYE_R + 2, cy - 2),
                          (0, 0, 0), -1)
    return img


class FaceRenderer:
    """The reactive face. Call render() once per frame, with the time."""

    def __init__(self, cfg, seed=None):
        self.cfg = cfg
        self.rng = random.Random(seed)
        self.gaze = [0.0, 0.0]
        self.mood = "neutral"
        self.openness = 1.0
        self.next_blink = None
        self.blink_at = None
        self.blinks = 0

    def render(self, t, face=None, frame_size=None, presence=None):
        """The face for time t (s). face: the person's Face in a camera image
        of frame_size (w, h), or None. presence: a controller.Presence."""
        cfg = self.cfg
        self.mood = self._mood(t, presence)

        tx, ty = self._target_gaze(t, face, frame_size)
        self.gaze[0] += GAZE_SMOOTHING * (tx - self.gaze[0])
        self.gaze[1] += GAZE_SMOOTHING * (ty - self.gaze[1])

        if self.next_blink is None:
            self.next_blink = t + self.rng.uniform(cfg.blink_min_s, cfg.blink_max_s)
        if self.blink_at is None and t >= self.next_blink:
            self.blink_at = t
            self.blinks += 1
            self.next_blink = t + self.rng.uniform(cfg.blink_min_s, cfg.blink_max_s)
        self.openness = 1.0
        if self.blink_at is not None:
            phase = (t - self.blink_at) / BLINK_S
            if phase >= 1.0:
                self.blink_at = None
            else:
                self.openness = 1.0 - 0.92 * math.sin(math.pi * phase)
        return draw_eyes(self.gaze, self.openness, self.mood)

    def neutral(self):
        """Open eyes looking straight ahead: the face left on at exit."""
        return draw_eyes()

    def _mood(self, t, presence):
        if presence is None:
            return "neutral"
        if presence.present and presence.arrived_at is not None \
                and t - presence.arrived_at < self.cfg.happy_s:
            return "happy"
        if not presence.present and presence.absent_for(t) >= self.cfg.sleepy_after_s:
            return "sleepy"
        return "neutral"

    def _target_gaze(self, t, face, frame_size):
        if face is not None and frame_size is not None:
            w, h = frame_size
            return (self.cfg.gaze_x_sign * (face.cx - w / 2.0) / (w / 2.0),
                    (face.cy - h / 2.0) / (h / 2.0))
        if self.mood == "sleepy":
            return 0.0, 0.4
        # Nobody in view: look slowly from side to side.
        return 0.7 * math.sin(2.0 * math.pi * t / 5.0), 0.0


class StaticFace:
    """An image file on the display, the same in every frame."""

    mood = "static"

    def __init__(self, path):
        image = cv2.imread(path)
        if image is None:
            raise FileNotFoundError(f"cannot read the face image {path}")
        self.image = cv2.resize(image, (SIZE, SIZE), interpolation=cv2.INTER_AREA)

    def render(self, t=0.0, face=None, frame_size=None, presence=None):
        return self.image

    def neutral(self):
        return self.image


def make_face(cfg, seed=None):
    """The face for cfg.face_mode; a relative eyes_path is taken from this
    module's folder."""
    mode = (cfg.face_mode or "reactive").lower()
    if mode == "reactive":
        return FaceRenderer(cfg, seed)
    if mode == "static":
        return StaticFace(os.path.join(APP_DIR, cfg.eyes_path))
    raise ValueError(f"unknown face mode: {cfg.face_mode!r} (use 'reactive' or 'static')")


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    cv2.imwrite(argv[1], draw_eyes(), [cv2.IMWRITE_JPEG_QUALITY, 95])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
