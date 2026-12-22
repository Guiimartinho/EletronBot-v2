"""robot.py, and the app, against the host SDK's library and the robot the
SDK emulates (where="loopback"): what the app sets is what the robot gets.

The library is the one in $ELECTRONBOT_SDK (the CI builds it), or else one
these tests build with CMake; they are skipped without CMake and a C
compiler.
"""
import json
import os
import shutil
import struct
import subprocess

import cv2
import numpy as np
import pytest

import main
import robot as robot_module
from face import draw_eyes
from robot import FACE_SIZE, Robot, electronbot


def _run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


@pytest.fixture(scope="session")
def sdk(tmp_path_factory):
    """The SDK library's path."""
    if os.environ.get("ELECTRONBOT_SDK"):
        found = electronbot.find_library()
        assert found, f"no {electronbot.LIBRARY_NAME} in ELECTRONBOT_SDK"
        return found
    cmake = shutil.which("cmake")
    if cmake is None:
        pytest.skip("no CMake to build the SDK")
    build = tmp_path_factory.mktemp("sdk-build")
    rc, out = _run([cmake, "-S", electronbot.SDK_DIR, "-B", str(build), "-DEB_WITH_LIBUSB=OFF",
                    "-DEB_BUILD_TESTS=OFF", "-DEB_BUILD_CLI=OFF"])
    if rc != 0:
        pytest.skip(f"CMake found no C compiler:\n{out[-2000:]}")
    rc, out = _run([cmake, "--build", str(build), "--config", "Release"])
    assert rc == 0, out[-4000:]
    return electronbot.find_library(str(build))


def received(sdk_robot):
    """What the emulated robot got last: the image (RGB), the enable flag and
    the six set-points."""
    sdk_robot.wait()
    frame, extra = sdk_robot.loopback_received()
    image = np.frombuffer(frame, np.uint8).reshape(FACE_SIZE, FACE_SIZE, 3)
    return image, extra[0], list(struct.unpack("<6f", extra[1:25]))


@pytest.fixture
def bot(sdk):
    r = Robot("loopback", sdk)
    assert r.connect(), r.error
    yield r
    r.close()


def test_pose_reaches_the_robot_as_floats_and_an_enable_flag(bot):
    bot.set_pose(head=5.5, body=-12.25, enable=True)
    assert bot.sync()
    _, enable, setpoints = received(bot.bot)
    assert enable == 1 and setpoints == [5.5, 0.0, 0.0, 0.0, 0.0, -12.25]
    bot.set_pose(1.0, 2.0, enable=False)
    assert bot.sync()
    assert received(bot.bot)[1] == 0


def test_measured_joints_come_one_frame_later(bot):
    bot.set_pose(head=5.5, body=-12.25)
    bot.sync()
    bot.sync()                  # the robot answers with where the frame before put it
    bot.bot.wait()
    assert bot.get_joints() == [5.5, 0.0, 0.0, 0.0, 0.0, -12.25]


def test_face_goes_out_as_rgb(bot):
    img = np.zeros((FACE_SIZE, FACE_SIZE, 3), np.uint8)
    img[:, :80] = (255, 0, 0)      # blue, in OpenCV's BGR
    img[:, 80:160] = (0, 255, 0)
    img[:, 160:] = (0, 0, 255)     # red
    bot.set_face(img)
    bot.sync()
    got = received(bot.bot)[0]
    assert tuple(got[0, 0]) == (0, 0, 255) and tuple(got[0, 200]) == (255, 0, 0)
    assert (got == cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).all()


def test_face_of_another_size_is_resized(bot):
    bot.set_face(np.full((100, 60, 3), 255, np.uint8))
    bot.sync()
    assert (received(bot.bot)[0] == 255).all()


def test_a_face_set_once_stays(bot):
    # The original SDK swapped two buffers at every sync, so a face set once
    # alternated with black.
    bot.set_face(draw_eyes())
    for _ in range(3):
        assert bot.sync()
        assert received(bot.bot)[0].any()
    assert bot.bot.frames == 3


def test_without_a_robot_nothing_is_sent(sdk):
    r = Robot("usb:dead:beef", sdk)
    assert not r.connect() and r.error
    assert not r.sync() and r.error
    r.close()
    r.close()


def test_after_disconnect_sync_fails_until_connect(bot):
    bot.disconnect()
    assert not bot.sync() and bot.error
    assert bot.connect() and bot.sync()


def test_missing_library(tmp_path):
    with pytest.raises(FileNotFoundError, match="not found"):
        Robot("loopback", str(tmp_path / "nowhere"))


@pytest.fixture
def robots(monkeypatch):
    """The Robots the app makes, each with what its emulated robot had got
    when the app closed it: (frames, image, enable, set-points)."""
    made = []

    class Recorded(Robot):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.closes = 0
            self.at_close = None
            made.append(self)

        def close(self):
            if self.closes == 0:
                try:
                    got = received(self.bot)        # waits for the last frame
                    self.at_close = (self.bot.frames, *got)
                except electronbot.RobotError:      # never connected
                    pass
            self.closes += 1
            super().close()

    monkeypatch.setattr(robot_module, "Robot", Recorded)
    return made


def test_app_drives_the_robot(sdk, robots, tmp_path, any_detector, scene):
    frames = tmp_path / "frames"
    frames.mkdir()
    for i in range(6):          # a face on the right, upside down like the robot camera
        cv2.imwrite(str(frames / f"f{i:02d}.png"), cv2.rotate(scene(480, 240), cv2.ROTATE_180))
    log = tmp_path / "log.json"
    assert main.main(["--no-vcam", "--robot", "loopback", "--sdk", sdk,
                      "--source", str(frames / "f%02d.png"), "--log", str(log)]) == 0
    entries = json.loads(log.read_text())["frames"]
    assert len(entries) == 6 and entries[-1]["yaw"] > 0       # turning right, towards the face
    # The robot reports where a frame put it one or two frames later: the
    # SDK sends from a thread, and the app reads the joints right after.
    for k in range(2, 6):
        body = entries[k]["joints"][5]
        assert body in (pytest.approx(entries[k - 1]["yaw"]), pytest.approx(entries[k - 2]["yaw"]))
    # At exit: one more frame, with the joints back to the middle and a
    # neutral face; then the robot is closed.
    (bot,) = robots
    sent, image, enable, setpoints = bot.at_close
    assert sent == 7 and enable == 1 and setpoints == [0.0] * 6
    assert (image == cv2.cvtColor(draw_eyes(), cv2.COLOR_BGR2RGB)).all()
    assert bot.closes >= 1


def test_app_stops_when_there_is_no_robot(sdk, robots, capsys, any_detector):
    assert main.main(["--no-vcam", "--robot", "usb:dead:beef", "--sdk", sdk]) == 1
    out = capsys.readouterr().out
    assert "Robot did not connect: " in out and robots[0].error in out
    assert robots[0].closes >= 1


def test_robot_is_closed_when_the_camera_fails(sdk, robots, tmp_path, capsys, any_detector):
    assert main.main(["--no-vcam", "--robot", "loopback", "--sdk", sdk,
                      "--source", str(tmp_path / "none%02d.png")]) == 1
    assert "Could not open" in capsys.readouterr().out
    (bot,) = robots
    assert bot.closes >= 1 and bot.at_close[0] == 0          # no frame went out
