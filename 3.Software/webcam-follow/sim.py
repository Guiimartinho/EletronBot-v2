"""An emulated ElectronBot, to run and test the app without hardware.

SimRobot has the Robot class's interface and the behaviour that the app
depends on:
  - what was set stays set until it is set again, as with the SDK;
  - joints that move towards their set-points at a servo's speed and report
    where they are (get_joints()); a set-point outside its joint's range is
    ignored, as the firmware does, and the joint stays where it was going.

SimCamera renders what the robot's camera sees: a room around the robot and
a person whose face follows a scripted path. The view turns with the
robot's body (joint j6), and the frames come out upside down, as the real
camera is mounted. truth() says where the face is in the upright image.

Angles: azimuth + is to the robot's right (the right of the camera image),
and a positive body yaw turns the robot that way, so yaw_sign = +1 is the
right calibration here. Elevation + is up.
"""
from dataclasses import dataclass

import cv2
import numpy as np

FACE_SIZE = 240
# The firmware's joint ranges (deg), j1..j6: head pitch, left arm roll, left
# arm pitch, right arm roll, right arm pitch, body yaw.
JOINT_LIMITS = ((-15, 15), (0, 30), (-20, 180), (0, 30), (-20, 180), (-90, 90))


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


class SimRobot:
    def __init__(self, fps=30.0, speed=200.0, connects=True):
        self.dt = 1.0 / fps
        self.speed = speed          # joint speed (deg/s)
        self.connects = connects    # what connect() answers
        self.connected = False
        self.error = ""
        self.enabled = False
        self.joints = [0.0] * 6     # measured angles (deg)
        self.targets = [0.0] * 6    # where the joints are going (deg)
        self.syncs = 0
        self.shown = np.zeros((FACE_SIZE, FACE_SIZE, 3), np.uint8)   # on the display (RGB)
        self._image = self.shown.copy()
        self._setpoints = [0.0] * 6
        self._enable = False

    def connect(self):
        self.connected = self.connects
        self.error = "" if self.connected else "no robot (emulated)"
        return self.connected

    def disconnect(self):
        self.connected = False

    def close(self):
        self.disconnect()

    def set_face(self, image):
        if image.shape[:2] != (FACE_SIZE, FACE_SIZE):
            image = cv2.resize(image, (FACE_SIZE, FACE_SIZE), interpolation=cv2.INTER_AREA)
        self._image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

    def set_pose(self, head=0.0, body=0.0, enable=True):
        self._setpoints = [float(head), 0.0, 0.0, 0.0, 0.0, float(body)]
        self._enable = bool(enable)

    def sync(self):
        if not self.connected:
            self.error = "not connected (emulated)"
            return False
        self.shown = self._image.copy()
        self.enabled = self._enable
        if self.enabled:
            step = self.speed * self.dt
            for j, (lo, hi) in enumerate(JOINT_LIMITS):
                if lo <= self._setpoints[j] <= hi:
                    self.targets[j] = self._setpoints[j]
                self.joints[j] += _clamp(self.targets[j] - self.joints[j], -step, step)
        self.syncs += 1
        return True

    def get_joints(self):
        return list(self.joints)

    def display(self):
        """What the display shows, as a BGR image."""
        return cv2.cvtColor(self.shown, cv2.COLOR_RGB2BGR)


@dataclass
class Waypoint:
    t: float            # time (s)
    az: float           # azimuth (deg), + = to the robot's right
    el: float = 0.0     # elevation (deg), + = up
    visible: bool = True


# Stands to the right, walks to the left (a little higher), leaves, and
# comes back slightly right and lower. Two waypoints at one time are a jump.
DEFAULT_PATH = (
    Waypoint(0.0, 25.0), Waypoint(3.0, 25.0),
    Waypoint(5.0, -30.0, 8.0), Waypoint(8.0, -30.0, 8.0),
    Waypoint(8.0, -30.0, 8.0, False), Waypoint(10.5, -30.0, 8.0, False),
    Waypoint(10.5, 10.0, -6.0), Waypoint(14.0, 10.0, -6.0),
)


def person_at(path, t):
    """The person's waypoint at time t, interpolated along the path."""
    i = max((k for k, wp in enumerate(path) if wp.t <= t), default=0)
    a = path[i]
    if i + 1 >= len(path) or path[i + 1].t <= a.t or t <= a.t:
        return Waypoint(t, a.az, a.el, a.visible)
    b = path[i + 1]
    f = (t - a.t) / (b.t - a.t)
    return Waypoint(t, a.az + f * (b.az - a.az), a.el + f * (b.el - a.el), a.visible)


def draw_person(img, cx, cy, s):
    """A person facing the camera, the face of height ~2.6*s centred at (cx, cy).

    Drawn so that both of the app's detectors find it (tests check that).
    """
    def ellipse(centre, axes, colour, start=0, end=360, thickness=-1):
        cv2.ellipse(img, (round(centre[0]), round(centre[1])), (round(axes[0]), round(axes[1])),
                    0, start, end, colour, thickness, cv2.LINE_AA)

    skin, hair, shirt = (150, 180, 225), (40, 50, 70), (120, 80, 50)
    shade = tuple(round(c * 0.85) for c in skin)
    cv2.rectangle(img, (round(cx - 0.45 * s), round(cy + 0.9 * s)),
                  (round(cx + 0.45 * s), round(cy + 1.7 * s)), shade, -1)          # neck
    ellipse((cx, cy + 2.3 * s), (2.0 * s, 0.9 * s), shirt)                          # shoulders
    ellipse((cx, cy - 0.25 * s), (1.08 * s, 1.25 * s), hair)                        # hair
    for side in (-1, 1):
        ellipse((cx + side * 0.98 * s, cy + 0.05 * s), (0.16 * s, 0.3 * s), shade)  # ears
    ellipse((cx, cy), (s, 1.3 * s), skin)                                          # face
    ellipse((cx, cy - 0.95 * s), (1.0 * s, 0.5 * s), hair, 180, 360)               # fringe
    for side in (-1, 1):
        ex, ey = cx + side * 0.38 * s, cy - 0.12 * s
        ellipse((ex, ey - 0.2 * s), (0.22 * s, 0.08 * s), hair, 180, 360, max(2, round(0.06 * s)))
        ellipse((ex, ey), (0.2 * s, 0.1 * s), (235, 235, 235))
        ellipse((ex, ey), (0.09 * s, 0.09 * s), (70, 90, 60))
        ellipse((ex, ey), (0.045 * s, 0.045 * s), (15, 15, 15))
    nose = tuple(round(c * 0.8) for c in skin)
    cv2.line(img, (round(cx + 0.05 * s), round(cy - 0.05 * s)),
             (round(cx + 0.08 * s), round(cy + 0.3 * s)), nose, max(1, round(0.04 * s)), cv2.LINE_AA)
    for side in (-1, 1):
        ellipse((cx + side * 0.08 * s, cy + 0.33 * s), (0.05 * s, 0.03 * s),
                tuple(round(c * 0.6) for c in skin))
    ellipse((cx, cy + 0.6 * s), (0.3 * s, 0.1 * s), (60, 60, 150), 0, 180, max(2, round(0.06 * s)))


def _draw_room(w, h, ppd, rng):
    """The room all around the robot, as a strip: azimuth -180..+180 deg
    from left to right, plus one view's width so every crop fits."""
    width = round(360 * ppd) + w
    top, bottom = np.array([200, 196, 188], np.float32), np.array([168, 166, 158], np.float32)
    column = (top + np.linspace(0.0, 1.0, h)[:, None] * (bottom - top)).astype(np.uint8)
    room = np.repeat(column[:, None, :], width, axis=1)
    floor = round(h * 0.78)
    room[floor:] = (110, 122, 138)

    def x(az):
        return round((az + 180.0) * ppd)

    for az in range(-180, 181, 20):                                                 # wall panels
        cv2.line(room, (x(az), 0), (x(az), floor), (150, 148, 140), 2)
    cv2.rectangle(room, (x(-75), round(h * 0.12)), (x(-45), round(h * 0.55)), (235, 214, 186), -1)
    cv2.rectangle(room, (x(-75), round(h * 0.12)), (x(-45), round(h * 0.55)), (245, 245, 245), 6)
    cv2.rectangle(room, (x(40), round(h * 0.18)), (x(58), floor), (58, 88, 128), -1)  # door
    cv2.rectangle(room, (x(-12), round(h * 0.14)), (x(2), round(h * 0.32)), (92, 140, 72), -1)
    cv2.rectangle(room, (x(70), round(h * 0.3)), (x(95), floor), (70, 70, 70), -1)    # cabinet
    return cv2.add(room, rng.integers(0, 10, room.shape, dtype=np.uint8))


class SimCamera:
    """The robot's camera in the emulated room: read() gives the next frame."""

    def __init__(self, robot, path=DEFAULT_PATH, size=(640, 480), hfov=60.0, fps=30.0,
                 rotated_180=True, face_px=40, seed=0):
        self.robot = robot
        self.path = path
        self.w, self.h = size
        self.hfov = hfov
        self.ppd = self.w / hfov    # pixels per degree (the view is linear in angle)
        self.fps = fps
        self.rotated_180 = rotated_180
        self.face_px = face_px
        self.frame_no = 0
        self.time = 0.0
        rng = np.random.default_rng(seed)
        self._room = _draw_room(self.w, self.h, self.ppd, rng)
        self._noise = [rng.integers(0, 6, (self.h, self.w, 3), dtype=np.uint8) for _ in range(4)]
        self._last = (person_at(path, 0.0), 0.0)

    @property
    def duration(self):
        return self.path[-1].t

    def read(self):
        self.time = self.frame_no / self.fps
        self.frame_no += 1
        yaw = self.robot.get_joints()[5]
        x0 = round((yaw - self.hfov / 2.0 + 180.0) * self.ppd)
        img = self._room[:, x0:x0 + self.w].copy()
        person = person_at(self.path, self.time)
        self._last = (person, yaw)
        x, y = self._project(person, yaw)
        if person.visible and -3 * self.face_px < x < self.w + 3 * self.face_px:
            draw_person(img, x, y, self.face_px)
        n = self.frame_no % 4
        img = cv2.subtract(cv2.add(img, self._noise[n]), self._noise[(n + 2) % 4])
        return cv2.rotate(img, cv2.ROTATE_180) if self.rotated_180 else img

    def truth(self):
        """Where the person's face is in the upright image of the last frame read."""
        person, yaw = self._last
        x, y = self._project(person, yaw)
        in_view = person.visible and 0 <= x < self.w and 0 <= y < self.h
        return {"visible": person.visible, "in_view": in_view, "az": round(person.az, 2),
                "el": round(person.el, 2), "x": round(x, 1), "y": round(y, 1)}

    def _project(self, person, yaw):
        return (self.w / 2.0 + (person.az - yaw) * self.ppd,
                self.h / 2.0 - person.el * self.ppd)

    def release(self):
        pass
