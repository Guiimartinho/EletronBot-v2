"""The imitation: from points to joints, waves, and the whole of it on a drawn person whose
angles are known."""
import hashlib
import math
import time

import cv2
import numpy as np
import pytest

import ebmimic.__main__ as program
from ebmimic import figure, mood, pose
from ebmimic.imitate import ARMS, REST, Imitator, OneEuro, Waves, arm, nod, turned
from ebmimic.pose import Person


def person(left=(10, 10), right=(10, 10), turn=0.0, face=0.0, up=-10.0, hide=(), depth=0.0):
    """Somebody with arms at these angles: (upper arm, forearm) from hanging, outwards.
    `turn` and `face`: how far the shoulders and the face are turned to their left."""
    world = np.zeros((33, 3))
    a = math.radians(turn)
    for side, (shoulder, elbow, wrist, out) in ARMS.items():
        world[shoulder] = out * 0.18 * math.cos(a), -0.45, out * 0.18 * math.sin(a)
        upper, fore = (math.radians(v) for v in (left if side == "left" else right))
        world[elbow] = world[shoulder] + 0.28 * np.array([out * math.sin(upper), math.cos(upper), depth])
        world[wrist] = world[elbow] + 0.25 * np.array([out * math.sin(fore), math.cos(fore), depth])
    world[pose.L_EAR], world[pose.R_EAR] = (0.07, -0.65, 0), (-0.07, -0.65, 0)
    f, u = math.radians(face), math.radians(up)
    world[pose.NOSE] = 0.1 * math.sin(f) * math.cos(u), -0.65 - 0.1 * math.sin(u), -0.1 * math.cos(f) * math.cos(u)
    seen = np.ones(33)
    seen[list(hide)] = 0
    return Person(world[:, :2] * 400 + 300, world, seen, 1.0)


# ------------------------------------------------------------------ joints


def test_the_arms():
    assert arm(person(), "left") == (0, 0)                              # hanging
    pitch, roll = arm(person(left=(90, 90)), "left")                    # out to the side
    assert pitch == pytest.approx(83, abs=2) and roll == 30
    pitch, roll = arm(person(left=(178, 178)), "left")                  # straight up
    assert pitch > 175 and roll < 15
    levels = [arm(person(right=(a, a)), "right")[0] for a in range(10, 181, 5)]
    assert all(b >= a for a, b in zip(levels, levels[1:]))              # the higher the hand...
    assert max(b - a for a, b in zip(levels, levels[1:])) < 15          # ...without a jump
    pitch, roll = arm(person(left=(35, 35), depth=0.5), "left")         # behind the back
    assert -20 <= pitch < -5 and roll == 0


def test_an_arm_partly_out_of_the_picture():
    p = person(left=(90, 90), hide=[pose.L_WRIST])
    assert arm(p, "left")[0] == pytest.approx(83, abs=2)                # the elbow says enough
    assert arm(person(hide=[pose.L_WRIST, pose.L_ELBOW]), "left") is None
    assert arm(person(hide=[pose.L_SHOULDER]), "left") is None
    joints = Imitator()(person(left=(90, 90), right=(90, 90), hide=[pose.R_SHOULDER]), 0.0)
    assert joints["right_pitch"] > 80 and joints["left_pitch"] == 0     # that one rests


def test_a_mirror_or_a_copy():
    raised = person(right=(170, 170))
    assert Imitator(mirror=True)(raised, 0.0)["left_pitch"] > 160
    copy = Imitator(mirror=False)(raised, 0.0)
    assert copy["right_pitch"] > 160 and copy["left_pitch"] == 0
    # Turned to their left: a mirror turns to its right, which is positive.
    assert Imitator(mirror=True)(person(turn=30, face=30), 0.0)["body"] == pytest.approx(39, abs=3)
    assert Imitator(mirror=False)(person(turn=30, face=30), 0.0)["body"] == pytest.approx(-39, abs=3)


def test_turning_and_nodding():
    assert turned(person()) == pytest.approx(0, abs=0.5)
    assert turned(person(face=40)) > 20
    assert turned(person(turn=-40)) < -20
    assert nod(person(up=15)) - nod(person(up=-10)) == pytest.approx(25, abs=1)
    assert nod(person(hide=[pose.NOSE])) is None
    robot = Imitator()
    assert robot(person(up=-12), 0.0)["head"] == 0                      # whatever they look at first
    for i in range(1, 20):
        joints = robot(person(up=3), i / 20)
    assert 8 < joints["head"] <= 15                                     # then they look up
    for i in range(20, 20 + 20 * 120):
        joints = robot(person(up=3), i / 20)
    assert abs(joints["head"]) < 1                                      # and it gets used to it


def test_everything_stays_in_the_robots_range():
    rng = np.random.default_rng(3)
    robot = Imitator()
    limits = {"head": (-15, 15), "left_roll": (0, 30), "left_pitch": (-20, 180), "right_roll": (0, 30),
              "right_pitch": (-20, 180), "body": (-90, 90)}
    for i in range(500):
        p = person(*(tuple(rng.uniform(0, 180, 2)) for _ in range(2)), turn=rng.uniform(-90, 90),
                   face=rng.uniform(-90, 90), up=rng.uniform(-60, 60), depth=rng.uniform(-1, 1))
        joints = robot(p, i / 10)
        assert set(joints) == set(REST)
        for name, angle in joints.items():
            assert limits[name][0] - 1e-6 <= angle <= limits[name][1] + 1e-6


def test_the_filter():
    rng = np.random.default_rng(1)
    still, quick = OneEuro(), OneEuro()
    out = [still(i / 20, 50 + rng.normal(0, 2)) for i in range(200)][50:]
    assert np.std(out) < 1.0                                            # what trembles, rests
    out = [quick(i / 20, 0 if i < 40 else 90) for i in range(80)]
    assert out[39] == 0 and out[45] > 75                                # what moves, moves
    assert quick(100.0, 5) == 5                                         # after a while without anybody


# ------------------------------------------------------------------- waves


def test_waving():
    def waves(lean, seconds=4.0, fps=20, lost=()):
        w, seen = Waves(), []
        for i in range(int(seconds * fps)):
            t = i / fps
            p = person(left=(95, 180 - lean(t)), hide=[pose.L_WRIST] if i in lost else ())
            if w(p, t):
                seen.append(t)
        return seen

    def swing(t):
        return 20 + 20 * math.sin(2 * math.pi * 1.4 * t)

    assert len(waves(swing)) == 1                                       # once, not at every swing
    assert len(waves(swing, seconds=9)) >= 2                            # and again if it goes on
    assert len(waves(swing, lost={9, 10, 21, 30})) == 1                 # a hand lost for a moment
    assert waves(lambda t: 20) == []                                    # a hand up is not a wave
    assert waves(lambda t: 20 + 4 * math.sin(9 * t)) == []              # nor one that trembles
    assert waves(lambda t: 100 + 30 * math.sin(9 * t)) == []            # nor one that is down


# ----------------------------------------------------- with the networks


def test_the_drawn_person(models):
    """The robot's arms against the true height of the hands, over the demonstration."""
    tracker, robot = pose.Tracker(models), Imitator()
    fps, off, waved = 12, [], []
    for i in range(int(figure.LENGTH * fps)):
        t = i / fps
        p = tracker(figure.frame(t))
        assert p is not None, f"lost at {t:.1f} s"
        joints = robot(p, t)
        if robot.waved:
            waved.append(t)
        true = figure.angles(t)
        for side, other, (u, f) in (("left", "right", true[:2]), ("right", "left", true[2:])):
            wrist = p.image[ARMS[side][2]] - p.image[ARMS[side][0]]
            got = math.degrees(math.atan2(ARMS[side][3] * wrist[0], wrist[1]))
            off.append(abs(got - figure.hand_height(u, f)))
            if figure.hand_height(u, f) > 150:
                assert joints[f"{other}_pitch"] > 120, t
    assert tracker.searches == 1                                        # it never lost them
    assert np.median(off) < 5 and np.percentile(off, 95) < 15
    assert len(waved) == 2 and 2.5 < waved[0] < 4.5 and 12.5 < waved[1] < 14.5
    assert joints == pytest.approx(REST, abs=12)                        # at the end, at rest


def test_nobody(models):
    tracker = pose.Tracker(models)
    wall = np.full((480, 640, 3), 170, np.uint8)
    assert tracker(wall) is None
    assert tracker(figure.frame(0)) is not None
    assert tracker(wall) is None and tracker.where is None              # they left
    assert tracker(cv2.resize(figure.frame(0), (320, 240))) is not None


def test_a_mood_needs_a_moment(models, monkeypatch):
    feels = mood.Mood(models / mood.MODEL)
    image = figure.frame(0)
    p = pose.Tracker(models)(image)
    shares = feels.probabilities(image, p)
    assert shares.shape == (7,) and shares.sum() == pytest.approx(1)
    assert feels.probabilities(image, p._replace(seen=np.zeros(33))) is None
    assert feels.probabilities(image, p._replace(image=p.image * 0.05)) is None     # too far away
    happy = np.eye(7)[mood.MOODS.index("happy")]
    monkeypatch.setattr(feels, "probabilities", lambda *a: happy)
    said = [feels(image, p, i * 0.1) for i in range(12)]
    assert said[0] == "neutral" and said[-1] == "happy" and said.count("neutral") >= 3


class Page:
    """In place of the Studio: what it was asked for."""

    def __init__(self):
        self.asked, self.previews = [], []

    def call(self, command, **args):
        self.asked.append((command, args))

    def preview(self, jpeg):
        self.previews.append(jpeg)

    def of(self, command):
        return [args for name, args in self.asked if name == command]


def test_what_the_studio_is_told(models):
    page, notes = Page(), []
    follower = program.Follower(page, models, tell=notes.append)
    wall = np.full((480, 640, 3), 170, np.uint8)
    for i in range(10):
        follower(wall, i * 0.1)
    assert notes == ["nobody"] and page.asked == []                     # nothing to do, nothing said
    for i in range(60):
        follower(figure.frame(i * 0.1), 1 + i * 0.1)
    assert notes == ["nobody", "following"]
    assert len(page.of("joints")) == 60 and set(page.of("joints")[0]) == {*REST, "soft"}
    assert any(f.get("expression") == "excited" for f in page.of("face"))       # it waved
    assert abs(page.of("face")[0]["look"][0]) < 0.2                     # they stand in front of it
    page.asked.clear()
    for i in range(30):
        follower(wall, 7 + i * 0.1)
    assert notes[-1] == "nobody" and page.of("center") == [{}]          # once, after a moment
    shown = cv2.imdecode(np.frombuffer(page.previews[-1], np.uint8), 1)
    assert shown.shape == (240, 320, 3) and 10 < len(page.previews) <= 100


# ------------------------------------------------------------- the program


def test_a_video_and_no_camera(tmp_path):
    path = str(tmp_path / "clip.avi")
    out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), 50, (320, 240))
    for i in range(12):
        out.write(np.full((240, 320, 3), i * 20, np.uint8))
    out.release()
    clip = program.Camera(path)
    assert clip.ok
    levels = []
    while (image := clip.read()) is not None:
        levels.append(int(image.mean()))
    clip.close()
    assert len(levels) >= 5 and levels == sorted(levels)
    assert not program.Camera(str(tmp_path / "nothing.avi")).ok


def test_the_options():
    args = program.parse([])
    assert (args.camera, args.copy, args.no_face, args.child) == ("0", False, False, False)
    assert program.parse(["--camera", "demo", "--copy"]).copy


def test_without_a_studio(capsys, monkeypatch):
    monkeypatch.setattr(program.Client, "wait", lambda self, seconds: False)
    assert program.main(["--camera", "demo", "--studio", "http://127.0.0.1:9"]) == 2
    assert "start it first" in capsys.readouterr().out


def test_from_the_page_to_the_robot(models, tmp_path):
    """The Studio starts the program, which moves its robot; and stops it, and the robot rests."""
    import asyncio
    import threading

    from aiohttp import web
    from ebstudio.apps import Apps
    from ebstudio.client import Client
    from ebstudio.engine import Engine
    from ebstudio.link import PythonLink
    from ebstudio.moves import Library
    from ebstudio.server import Studio

    engine = Engine("loopback", opener=lambda where, library: PythonLink())
    ready, end = threading.Event(), {}

    def run():
        async def serve():
            studio = Studio(engine, Library(tmp_path), apps=Apps())
            runner = web.AppRunner(studio.app())
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            end["url"] = studio.apps.url = "http://127.0.0.1:%d" % runner.addresses[0][1]
            end["loop"], end["event"] = asyncio.get_running_loop(), asyncio.Event()
            ready.set()
            await end["event"].wait()
            await runner.cleanup()
        asyncio.run(serve())

    engine.start()
    thread = threading.Thread(target=run)
    thread.start()
    try:
        assert ready.wait(10)
        studio = Client(end["url"])
        studio.call("app", name="mimic", on=True, camera="demo")
        highest, until = 0.0, time.monotonic() + 40
        while highest < 100 and time.monotonic() < until:
            state = studio.state()
            assert state["apps"]["mimic"]["on"], state["apps"]
            highest = max(highest, state["joints"]["right_pitch"])
            time.sleep(0.1)
        assert highest >= 100 and state["apps"]["mimic"]["note"] == "following"
        studio.call("app", name="mimic", on=False)
        time.sleep(1.5)
        state = studio.state()
        assert state["apps"] == {} and state["joints"] == pytest.approx(REST, abs=0.1)
    finally:
        end["loop"].call_soon_threadsafe(end["event"].set)
        thread.join(15)
        engine.stop()


def test_the_download(tmp_path, monkeypatch):
    fetch = program.models
    monkeypatch.setenv("EBMIMIC_MODELS", str(tmp_path / "there"))
    assert fetch.folder() == tmp_path / "there" and len(fetch.missing()) == 3
    source = tmp_path / "zoo"
    names = {}
    for name in fetch.MODELS:
        (source / name).parent.mkdir(parents=True)
        (source / name).write_bytes(name.encode())
        names[name] = hashlib.sha256(name.encode()).hexdigest()
    first = next(iter(names))
    monkeypatch.setattr(fetch, "MODELS", {**names, first: "0" * 64})
    with pytest.raises(ValueError, match="SHA-256"):
        fetch.fetch(base=source.as_uri())
    assert list((tmp_path / "there").iterdir()) == []                   # nothing half done
    monkeypatch.setattr(fetch, "MODELS", names)
    assert fetch.fetch(base=source.as_uri()) == tmp_path / "there" and fetch.missing() == []
    assert fetch.main([]) == 0                                          # nothing more to download
