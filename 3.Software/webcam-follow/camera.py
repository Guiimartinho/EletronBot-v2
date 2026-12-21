"""Camera input: the robot's UVC camera, another camera, or a recording.

Frames come as the camera gives them; the app turns them upright (the
robot's camera is mounted upside down).
"""
import sys
import time

import cv2


class Camera:
    def __init__(self, source=0):
        """source: a camera index, or a video file or image-sequence pattern
        (for example frames/%03d.png)."""
        if isinstance(source, int) and sys.platform == "win32":
            # DirectShow opens UVC cameras quickly on Windows.
            self.cap = cv2.VideoCapture(source, cv2.CAP_DSHOW)
        else:
            self.cap = cv2.VideoCapture(source)
        if not self.cap.isOpened():
            raise RuntimeError(f"Could not open the camera or video {source!r}")
        self.t0 = time.monotonic()
        self.time = 0.0     # seconds since opening, at the last frame read

    def read(self):
        """The next frame, or None if there is none."""
        ok, frame = self.cap.read()
        self.time = time.monotonic() - self.t0
        return frame if ok else None

    def release(self):
        if self.cap.isOpened():
            self.cap.release()
