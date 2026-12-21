"""The emulator: the SDK's buffers, the joints, and the camera's view."""
import cv2
import numpy as np
import pytest

from face import draw_eyes
from sim import DEFAULT_PATH, SimCamera, SimRobot, Waypoint, person_at


def connected(**kw):
    bot = SimRobot(**kw)
    assert bot.connect()
    return bot


def test_a_face_set_once_shows_in_every_other_frame_only():
    # This is what the SDK does with its two buffers, and why the app sets
    # the face before every sync.
    bot = connected()
    bot.set_face(draw_eyes())
    shown = []
    for _ in range(4):
        bot.set_pose()
        bot.sync()
        shown.append(bool(bot.shown.any()))
    assert shown == [True, False, True, False]


def test_a_face_set_before_every_sync_always_shows():
    bot = connected()
    shown = []
    for _ in range(4):
        bot.set_face(draw_eyes())
        bot.set_pose()
        bot.sync()
        shown.append(bool(bot.shown.any()))
    assert shown == [True] * 4


def test_face_is_resized_and_kept_as_rgb():
    bot = connected()
    blue = np.zeros((100, 100, 3), np.uint8)
    blue[..., 0] = 255
    bot.set_face(blue)
    bot.sync()
    assert bot.shown.shape == (240, 240, 3)
    assert (bot.shown[..., 2] == 255).all() and not bot.shown[..., 0].any()
    assert (bot.display()[..., 0] == 255).all()


def test_joints_move_at_servo_speed_and_stop_at_their_limits():
    bot = connected(fps=50, speed=100)          # 2 degrees per sync
    bot.set_pose(head=40, body=10)
    bot.sync()
    assert bot.get_joints()[0] == pytest.approx(2.0) and bot.get_joints()[5] == pytest.approx(2.0)
    for _ in range(20):
        bot.set_pose(head=40, body=10)
        bot.sync()
    assert bot.get_joints()[0] == pytest.approx(15.0)    # the head's limit
    assert bot.get_joints()[5] == pytest.approx(10.0)


def test_disabled_joints_stay_put():
    bot = connected()
    bot.set_pose(body=30, enable=False)
    bot.sync()
    assert not bot.enabled and bot.get_joints()[5] == 0.0


def test_sync_needs_a_connection():
    bot = SimRobot(connects=False)
    assert bot.connect() is False and bot.sync() is False
    bot.connects = True
    assert bot.connect() and bot.sync() and bot.syncs == 1
    bot.close()
    assert not bot.connected


def test_person_path():
    assert person_at(DEFAULT_PATH, -1.0).az == 25.0
    mid = person_at(DEFAULT_PATH, 4.0)            # walking from +25 to -30, el 0 to 8
    assert mid.az == pytest.approx(-2.5) and mid.el == pytest.approx(4.0) and mid.visible
    assert not person_at(DEFAULT_PATH, 9.0).visible
    back = person_at(DEFAULT_PATH, 10.5)          # a jump: the later waypoint counts
    assert back.visible and back.az == 10.0
    assert person_at(DEFAULT_PATH, 99.0).az == 10.0


def test_view_turns_with_the_body():
    bot = SimRobot()
    cam = SimCamera(bot, rotated_180=False)
    cam.read()
    assert cam.time == 0.0
    assert cam.truth()["x"] == pytest.approx(320 + 25 * 640 / 60, abs=0.05)
    bot.joints[5] = 25.0
    cam.read()
    assert cam.time == pytest.approx(1 / 30)
    assert cam.truth()["x"] == pytest.approx(320.0) and cam.truth()["in_view"]


def test_frames_come_upside_down_like_the_robot_camera():
    bot = SimRobot()
    upright = SimCamera(bot, rotated_180=False).read()
    mounted = SimCamera(bot, rotated_180=True).read()
    assert (cv2.rotate(mounted, cv2.ROTATE_180) == upright).all()


def test_the_detector_finds_the_emulated_person(any_detector):
    cam = SimCamera(SimRobot(), rotated_180=False)
    face = any_detector.detect(cam.read())
    assert face is not None and abs(face.cx - cam.truth()["x"]) < 10


def test_a_person_outside_the_view():
    cam = SimCamera(SimRobot(), path=(Waypoint(0.0, 80.0),))
    frame = cam.read()
    truth = cam.truth()
    assert truth["visible"] and not truth["in_view"] and cam.duration == 0.0
    assert frame.shape == (480, 640, 3)
