"""The whole app against the emulator: the closed loop, and the command line."""
import json

import cv2
import pytest

import detector
import main
from config import Config
from face import FaceRenderer
from sim import SimCamera, SimRobot
from tracker import FaceTracker, make_visual_tracker


@pytest.fixture(scope="module")
def run(any_detector):
    """The emulator's scripted visit (14 s at 30 fps) with the app in the loop."""
    cfg = Config()
    robot = SimRobot(fps=cfg.target_fps)
    robot.connect()
    cam = SimCamera(robot, fps=cfg.target_fps)
    tracker = FaceTracker(any_detector, make_visual_tracker("auto"), cfg.detect_every,
                          cfg.max_unconfirmed)
    app = main.App(cfg, tracker, robot, FaceRenderer(cfg, seed=0))
    records = []
    for _ in range(round(cam.duration * cfg.target_fps)):
        s = app.step(cam.read(), cam.time)
        records.append({"t": s.t, "face": s.face, "yaw": s.yaw, "pitch": s.pitch,
                        "body": s.joints[5], "mood": s.mood, "shown": bool(robot.shown.any()),
                        "truth": cam.truth()})
    return records


def window(run, t0, t1):
    return [r for r in run if t0 <= r["t"] < t1]


def test_turns_to_face_the_person(run):
    for r in window(run, 2.0, 3.0):
        assert abs(r["body"] - 25.0) < 2.0
        assert abs(r["truth"]["x"] - 320) < 25


def test_follows_the_person_across_the_room(run):
    for r in window(run, 6.5, 8.0):
        assert abs(r["body"] + 30.0) < 2.0


def test_drifts_back_to_the_middle_when_alone(run):
    alone = window(run, 8.0, 10.5)
    assert all(r["face"] is None for r in alone[Config().max_unconfirmed:])
    assert abs(alone[-1]["body"]) < abs(alone[0]["body"]) / 2


def test_welcomes_the_person_back(run):
    back = window(run, 10.5, 14.0)
    assert "happy" in [r["mood"] for r in back[:10]]
    assert min(r["pitch"] for r in back[:20]) < -3.5          # the nod
    for r in window(run, 12.5, 14.0):
        assert abs(r["body"] - 10.0) < 2.0 and r["mood"] == "neutral"


def test_head_follows_the_height_of_the_face(run):
    assert all(r["pitch"] > 2.0 for r in window(run, 6.5, 8.0))     # 8 deg above
    assert all(r["pitch"] < -2.0 for r in window(run, 12.5, 14.0))  # 6 deg below


def test_finds_the_face_whenever_it_is_in_view(run):
    in_view = [r for r in run if r["truth"]["in_view"]]
    assert sum(1 for r in in_view if r["face"]) >= 0.95 * len(in_view)
    stale = sum(1 for r in run if r["face"] and not r["truth"]["in_view"])
    assert stale <= Config().max_unconfirmed      # a track outliving the person, at most


def test_display_never_shows_a_black_frame(run):
    assert all(r["shown"] for r in run)


def test_command_line_emulation_writes_a_log_and_a_recording(tmp_path, any_detector):
    log, rec = tmp_path / "run.json", tmp_path / "run.gif"
    assert main.main(["--sim", "--no-vcam", "--frames", "45", "--log", str(log),
                      "--record", str(rec)]) == 0
    data = json.loads(log.read_text())
    assert data["summary"]["frames"] == 45 and len(data["frames"]) == 45
    assert data["summary"]["found"] >= 40 and data["frames"][0]["truth"]["visible"]
    error = data["summary"]["median_error_px"]
    assert error == round(error, 1) and error < 3       # in tenths of a pixel
    from PIL import Image
    assert Image.open(rec).n_frames == 15                # every third frame


def test_command_line_with_a_recording_and_no_robot(tmp_path, any_detector, scene):
    # Frames upside down, as the robot's camera gives them.
    for i in range(5):
        cv2.imwrite(str(tmp_path / f"f{i:02d}.png"),
                    cv2.rotate(scene(300 + 10 * i, 240), cv2.ROTATE_180))
    log, video = tmp_path / "log.json", tmp_path / "run.avi"
    assert main.main(["--no-robot", "--no-vcam", "--source", str(tmp_path / "f%02d.png"),
                      "--log", str(log), "--record", str(video)]) == 0
    frames = json.loads(log.read_text())["frames"]
    assert len(frames) == 5 and all(f["face"] for f in frames)
    assert abs(frames[-1]["face"][0] - 340) < 12 and "joints" not in frames[-1]
    assert video.stat().st_size > 0


def test_command_line_errors(monkeypatch, capsys, tmp_path, any_detector):
    with pytest.raises(SystemExit):
        main.parse_args(["--sim", "--no-robot"])
    with pytest.raises(SystemExit):
        main.parse_args(["--detector", "dnn"])

    monkeypatch.setattr(detector, "find_model", lambda *a, **k: None)
    assert main.main(["--sim", "--no-vcam", "--detector", "yunet"]) == 1
    assert "fetch.py" in capsys.readouterr().out

    assert main.main(["--no-vcam", "--sdk", str(tmp_path / "nowhere")]) == 1
    out = capsys.readouterr().out
    assert "SDK library" in out and "not found" in out

    assert main.main(["--no-robot", "--no-vcam", "--source", str(tmp_path / "none%02d.png")]) == 1
    assert "Could not open" in capsys.readouterr().out


def test_command_line_overrides_reach_the_config(monkeypatch, any_detector):
    seen = {}

    def fake_face(cfg):
        seen.update(face=cfg.face_mode, tracker=cfg.tracker)
        raise ValueError("stop here")

    monkeypatch.setattr(main, "make_face", fake_face)
    assert main.main(["--sim", "--face", "static", "--tracker", "template"]) == 1
    assert seen == {"face": "static", "tracker": "template"}


def test_preview_window_and_quitting_with_q(monkeypatch, any_detector):
    keys = iter([-1, -1, ord("q")])
    shown = []
    monkeypatch.setattr(cv2, "imshow", lambda title, img: shown.append(img.shape))
    monkeypatch.setattr(cv2, "waitKey", lambda ms: next(keys))
    monkeypatch.setattr(cv2, "destroyAllWindows", lambda: shown.append("closed"))
    assert main.main(["--sim", "--no-vcam", "--preview", "--frames", "10"]) == 0
    assert shown == [(480, 640, 3)] * 3 + ["closed"]


def test_ctrl_c_parks_the_robot(monkeypatch, capsys, any_detector):
    robots = []

    def interrupted(self, raw, t):
        robots.append(self.robot)
        raise KeyboardInterrupt

    monkeypatch.setattr(main.App, "step", interrupted)
    assert main.main(["--sim", "--no-vcam"]) == 0
    assert "Stopping" in capsys.readouterr().out
    assert robots[0].syncs == 1 and not robots[0].connected     # parked, then closed


def test_a_camera_without_frames(monkeypatch, capsys, any_detector):
    class Silent:
        time = 0.0

        def __init__(self, source):
            self.released = False

        def read(self):
            return None

        def release(self):
            self.released = True

    monkeypatch.setattr(main, "Camera", Silent)
    assert main.main(["--no-robot", "--no-vcam"]) == 1
    assert "Could not read" in capsys.readouterr().out


def test_says_once_that_the_robot_stopped_answering(any_detector, capsys):
    cfg = Config()
    robot = SimRobot(fps=cfg.target_fps)
    robot.connect()
    cam = SimCamera(robot, fps=cfg.target_fps)
    tracker = FaceTracker(any_detector, make_visual_tracker("none"), cfg.detect_every,
                          cfg.max_unconfirmed)
    app = main.App(cfg, tracker, robot, FaceRenderer(cfg, seed=0))
    app.step(cam.read(), cam.time)
    robot.disconnect()                  # unplugged: the app goes on without it
    for _ in range(3):
        app.step(cam.read(), cam.time)
    robot.connect()                     # back
    app.step(cam.read(), cam.time)
    robot.disconnect()
    app.step(cam.read(), cam.time)
    out = capsys.readouterr().out
    assert out.count("The robot stopped answering: not connected (emulated)") == 2
