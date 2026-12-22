"""Virtual-camera output with digital vertical re-centering.

The robot camera cannot tilt mechanically (no joint moves it vertically), so
vertical tracking is approximated by shifting the frame so the face sits
on the output's vertical center. The shift is smoothed, and limited to a
quarter of the height. Needs pyvirtualcam with a backend: OBS Studio's
virtual camera on Windows and macOS, a v4l2loopback device on Linux
(sudo modprobe v4l2loopback exclusive_caps=1 card_label=ElectronBot).
"""
import cv2
import numpy as np


def shift_vertical(frame, shift):
    """The frame moved down by `shift` pixels (up if negative); black where
    the picture moved away."""
    if shift == 0:
        return frame
    h, w = frame.shape[:2]
    m = np.float32([[1, 0, 0], [0, 1, shift]])
    return cv2.warpAffine(frame, m, (w, h))


class Recenter:
    """The smoothed vertical shift that brings the face to the centre."""

    def __init__(self, smoothing=0.2, max_shift=0.25):
        self.smoothing = smoothing      # share of the remaining way per frame
        self.max_shift = max_shift      # as a fraction of the height
        self.shift = 0.0

    def update(self, face_cy, height):
        target = 0.0 if face_cy is None else height / 2.0 - face_cy
        limit = self.max_shift * height
        target = max(-limit, min(limit, target))
        self.shift += self.smoothing * (target - self.shift)
        return self.shift


class VCam:
    def __init__(self, width: int, height: int, fps: int = 30, recenter: bool = True):
        import pyvirtualcam   # only this output needs it

        self.w = width
        self.h = height
        self.cam = pyvirtualcam.Camera(width=width, height=height, fps=fps)
        # What meeting apps list it as: "OBS Virtual Camera", or /dev/videoN.
        self.device = getattr(self.cam, "device", "the virtual camera")
        self.recenter = Recenter() if recenter else None

    def push(self, step) -> bool:
        frame = step.frame
        if self.recenter is not None:
            shift = self.recenter.update(step.face.cy if step.face else None, self.h)
            frame = shift_vertical(frame, int(round(shift)))
        self.cam.send(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        self.cam.sleep_until_next_frame()
        return True

    def close(self) -> None:
        self.cam.close()
