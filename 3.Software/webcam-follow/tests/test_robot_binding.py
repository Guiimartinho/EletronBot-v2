"""robot.py's ctypes binding, against a stand-in for the SDK DLL.

The stand-in (fake_sdk/fake_sdk.c) is built with the host's C compiler; the
tests are skipped without one. It has the SDK's functions and its two frame
buffers, and keeps what it receives, so the tests see exactly what the
binding passes through the C interface.
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys

import cv2
import numpy as np
import pytest

import main
from face import draw_eyes
from robot import FACE_SIZE, Robot

HERE = os.path.dirname(os.path.abspath(__file__))
DLL = "ElectronBotSDK-LowLevel.dll"   # the SDK's name, on every OS


@pytest.fixture(scope="module")
def sdk_dir(tmp_path_factory):
    cc = shutil.which("cc") or shutil.which("gcc")
    if cc is None:
        pytest.skip("no C compiler to build the stand-in SDK")
    out = tmp_path_factory.mktemp("sdk")
    flags = ["-shared", "-O1"] + (["-static-libgcc"] if sys.platform == "win32" else ["-fPIC"])
    subprocess.run([cc, *flags, "-o", str(out / DLL), os.path.join(HERE, "fake_sdk", "fake_sdk.c")],
                   check=True)
    return str(out)


@pytest.fixture
def fake(sdk_dir):
    lib = ctypes.CDLL(os.path.join(sdk_dir, DLL))
    lib.fake_sent_frame.restype = ctypes.POINTER(ctypes.c_uint8)
    lib.fake_reset()
    return lib


def sent_frame(fake):
    return np.ctypeslib.as_array(fake.fake_sent_frame(), shape=(FACE_SIZE, FACE_SIZE, 3)).copy()


def sent_setpoints(fake):
    buf = (ctypes.c_float * 6)()
    fake.fake_sent_setpoints(buf)
    return list(buf)


@pytest.fixture
def bot(sdk_dir, fake):
    robot = Robot(sdk_dir, DLL)
    assert robot.connect()
    yield robot
    robot.close()


def test_pose_reaches_the_sdk_as_floats_and_a_bool(bot, fake):
    bot.set_pose(head=5.5, body=-12.25, enable=True)
    assert bot.sync()
    assert sent_setpoints(fake) == [5.5, 0.0, 0.0, 0.0, 0.0, -12.25]
    assert fake.fake_sent_enable() == 1
    assert bot.get_joints() == [5.5, 0.0, 0.0, 0.0, 0.0, -12.25]
    bot.set_pose(1.0, 2.0, enable=False)
    bot.sync()
    assert fake.fake_sent_enable() == 0


def test_face_goes_out_as_rgb(bot, fake):
    img = np.zeros((FACE_SIZE, FACE_SIZE, 3), np.uint8)
    img[:, :80] = (255, 0, 0)      # blue, in OpenCV's BGR
    img[:, 80:160] = (0, 255, 0)
    img[:, 160:] = (0, 0, 255)     # red
    bot.set_face(img)
    bot.sync()
    got = sent_frame(fake)
    assert tuple(got[0, 0]) == (0, 0, 255) and tuple(got[0, 200]) == (255, 0, 0)
    assert (got == cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).all()


def test_face_of_another_size_is_resized(bot, fake):
    bot.set_face(np.full((100, 60, 3), 255, np.uint8))
    bot.sync()
    assert (sent_frame(fake) == 255).all()


def test_the_sdk_needs_the_face_before_every_sync(bot, fake):
    bot.set_face(draw_eyes())
    bot.sync()
    assert sent_frame(fake).any()
    bot.sync()                                 # the other buffer: never written
    assert not sent_frame(fake).any()


def test_no_sync_without_a_connection_and_close_frees_once(sdk_dir, fake):
    fake.fake_set_connect_answer(0)
    robot = Robot(sdk_dir, DLL)
    assert not robot.connect() and not robot.sync()
    robot.close()
    robot.close()
    assert fake.fake_deletes() == 1


def test_missing_dll_folder(tmp_path):
    with pytest.raises(FileNotFoundError):
        Robot(str(tmp_path / "nowhere"))


def test_app_drives_the_sdk(sdk_dir, fake, tmp_path, any_detector, scene):
    frames = tmp_path / "frames"
    frames.mkdir()
    for i in range(6):          # a face on the right, upside down like the robot camera
        cv2.imwrite(str(frames / f"f{i:02d}.png"), cv2.rotate(scene(480, 240), cv2.ROTATE_180))
    log = tmp_path / "log.json"
    assert main.main(["--no-vcam", "--dll-dir", sdk_dir, "--source", str(frames / "f%02d.png"),
                      "--log", str(log)]) == 0
    entries = json.loads(log.read_text())["frames"]
    assert len(entries) == 6 and entries[-1]["yaw"] > 0       # turning right, towards the face
    assert entries[-1]["joints"][5] == entries[-1]["yaw"]
    # At exit: the joints back to the middle, a neutral face, and the SDK freed.
    assert fake.fake_syncs() == 7
    assert sent_setpoints(fake) == [0.0] * 6
    assert (sent_frame(fake) == cv2.cvtColor(draw_eyes(), cv2.COLOR_BGR2RGB)).all()
    assert fake.fake_deletes() == 1


def test_app_stops_when_the_robot_does_not_answer(sdk_dir, fake, capsys, any_detector):
    fake.fake_set_connect_answer(0)
    assert main.main(["--no-vcam", "--dll-dir", sdk_dir]) == 1
    assert "did not connect" in capsys.readouterr().out
    assert fake.fake_deletes() == 1


def test_robot_is_closed_when_the_camera_fails(sdk_dir, fake, tmp_path, capsys, any_detector):
    assert main.main(["--no-vcam", "--dll-dir", sdk_dir,
                      "--source", str(tmp_path / "none%02d.png")]) == 1
    assert "Could not open" in capsys.readouterr().out
    assert fake.fake_deletes() == 1 and fake.fake_syncs() == 0


def test_disconnect_keeps_the_sdk_object(bot, fake):
    bot.disconnect()
    assert not bot.sync() and fake.fake_deletes() == 0
