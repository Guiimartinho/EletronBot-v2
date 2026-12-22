"""check_robot.py against the robot the SDK emulates, and without a robot or
an SDK. The SDK library is the one in $ELECTRONBOT_SDK (the CI builds it)
or in the SDK's build folder; without one the tests are skipped."""
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import check_robot  # noqa: E402
from check_robot import electronbot  # noqa: E402


@pytest.fixture(scope="session")
def sdk():
    found = electronbot.find_library()
    if found is None:
        pytest.skip("no SDK library: build 3.Software/electronbot-sdk, or set ELECTRONBOT_SDK")
    return found


def test_passes_against_the_emulated_robot(sdk, capsys):
    assert check_robot.main(["--robot", "loopback", "--sdk", sdk, "--max-cam", "0"]) == 0
    out = capsys.readouterr().out
    assert "connected (loopback)" in out and "a black frame sent, motors off" in out
    assert "j6 body" in out and "RESULT: PASS" in out
    assert "its gesture sensor answers" in out and "its motion sensor answers" in out


def test_says_which_servos_do_not_answer(sdk, capsys, monkeypatch):
    monkeypatch.setattr(check_robot.electronbot.Robot, "health",
                        lambda self: {"blocked": [], "missing": [3, 6], "parked": False})
    assert check_robot.main(["--robot", "loopback", "--max-cam", "0"]) != 0
    out = capsys.readouterr().out
    assert "2 of 6 servos do not answer" in out
    assert out.count("no answer from its servo") == 2 and "j3 left arm pitch    no answer" in out


def test_says_which_sensor_does_not_answer(sdk, capsys, monkeypatch):
    monkeypatch.setattr(check_robot.electronbot.Robot, "senses", lambda self: {"gestures": False, "motion": True})
    assert check_robot.main(["--robot", "loopback", "--sdk", sdk, "--max-cam", "0"]) == 0       # it does without it
    out = capsys.readouterr().out
    assert "[warn] its gesture sensor does not answer" in out and "its motion sensor answers" in out
    monkeypatch.setattr(check_robot.electronbot.Robot, "senses", lambda self: None)             # the original firmware
    assert check_robot.main(["--robot", "loopback", "--sdk", sdk, "--max-cam", "0"]) == 0
    assert "sensor" not in capsys.readouterr().out


def test_fails_without_a_robot(sdk, capsys):
    assert check_robot.main(["--robot", "usb:dead:beef", "--sdk", sdk, "--max-cam", "0"]) == 1
    out = capsys.readouterr().out
    assert "[FAIL] no connection: " in out and "RESULT: FAIL" in out


def test_fails_without_the_sdk(tmp_path, capsys):
    assert check_robot.main(["--sdk", str(tmp_path), "--max-cam", "0"]) == 1
    out = capsys.readouterr().out
    assert "not found" in out and "=== Robot ===" not in out


def test_the_robot_is_read_from_the_environment(sdk, capsys, monkeypatch):
    monkeypatch.setenv("ELECTRONBOT_ROBOT", "loopback")
    assert check_robot.main(["--sdk", sdk, "--max-cam", "0"]) == 0
    assert "connected (loopback)" in capsys.readouterr().out
