"""The robot, through the host SDK (3.Software/electronbot-sdk).

The SDK's Python binding (electronbot-sdk/python/electronbot.py) loads the
SDK library: electronbot.dll on Windows, libelectronbot.so on Linux,
libelectronbot.dylib on macOS. Build it once (see the SDK's README), or
point ELECTRONBOT_SDK (or the app's --sdk) at it.

Every sync() sends one frame: the 240x240 image for the display and the six
joint set-points. It returns at once: the SDK sends the frame from a thread,
and the next sync() waits for it. What was set stays set until it is set
again.

Joints, as the firmware numbers them: j1 head pitch (-15 to 15 deg), j2 left
arm roll, j3 left arm pitch, j4 right arm roll, j5 right arm pitch, j6 body
yaw (-90 to 90 deg). The app moves j1 and j6 only.
"""
import os
import sys

import cv2
import numpy as np

SDK_PYTHON = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "electronbot-sdk", "python"))
if SDK_PYTHON not in sys.path:
    sys.path.append(SDK_PYTHON)

import electronbot  # noqa: E402

FACE_SIZE = electronbot.WIDTH
HOLD = 2.0      # seconds the robot holds its pose if the app hangs, then it goes to rest


class Robot:
    """The app's robot. connect() and sync() answer True or False, and
    `error` says why the last of them failed.

    where: "usb" (the first robot on USB), "usb:VVVV:PPPP", or "loopback"
    (a robot emulated inside the SDK); None for $ELECTRONBOT_ROBOT, or else
    "usb". library: the SDK library or its folder; None to look for it."""

    def __init__(self, where=None, library=None):
        self.where = where or None
        self.bot = electronbot.Robot(library=library or None, connect=False)
        self.error = ""

    def connect(self) -> bool:
        return self._try(self.bot.set_hold, HOLD) and self._try(self.bot.connect, self.where)

    def disconnect(self) -> None:
        """Wait for the last frame to go out, then close the USB device."""
        self.bot.disconnect()

    def close(self) -> None:
        """Disconnect and free the SDK's handle. The Robot is unusable after."""
        self.bot.close()

    def set_face(self, image) -> None:
        """The image for the display: BGR, as OpenCV gives it; resized to
        240x240 if needed."""
        if image.shape[:2] != (FACE_SIZE, FACE_SIZE):
            image = cv2.resize(image, (FACE_SIZE, FACE_SIZE), interpolation=cv2.INTER_AREA)
        self.bot.set_image(np.ascontiguousarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB)))

    def set_pose(self, head: float = 0.0, body: float = 0.0, enable: bool = True) -> None:
        """Joint set-points: head pitch (j1) and body yaw (j6); the arms stay
        at 0."""
        self.bot.set_joints([head, 0.0, 0.0, 0.0, 0.0, body], enable)

    def sync(self) -> bool:
        """Send the frame. False if the frame before it failed, or there is no
        connection."""
        return self._try(self.bot.sync)

    def get_joints(self) -> list:
        """The six measured joint angles, as of the last frame the robot
        answered."""
        return self.bot.joints()

    def _try(self, call, *args) -> bool:
        try:
            call(*args)
        except electronbot.RobotError as e:
            self.error = str(e)
            return False
        self.error = ""
        return True
