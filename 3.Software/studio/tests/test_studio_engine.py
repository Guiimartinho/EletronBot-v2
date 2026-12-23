"""The engine, on an emulated robot and with a clock moved by hand, and the face it draws."""
import io
import time

import numpy as np
import pytest
from PIL import Image

from ebstudio import cards, faces, joints, link, sdk
from ebstudio.engine import FPS, Engine, Picture
from ebstudio.faces import LOOKS, Face
from ebstudio.link import LinkError, PythonLink
from ebstudio.moves import Library, Move
from ebstudio.reflexes import REFLEXES

REST = dict.fromkeys(joints.NAMES, 0.0)


class RealRobot(PythonLink):
    """A robot as if on USB: its joints were left somewhere, and it can be unplugged."""

    def __init__(self, at=None):
        super().__init__()
        self.where, self.emulated = "usb", False
        self.at.update(at or {})
        self.sent, self.dead, self.closed = [], False, False

    def send(self, rgb, pose, motors):
        if self.dead:
            raise LinkError("the robot was unplugged")
        self.sent.append((dict(pose), motors))
        return super().send(rgb, pose, motors)

    def close(self):
        self.closed = True


def png(color=(200, 10, 10), size=(300, 200), mode="RGB"):
    out = io.BytesIO()
    Image.new(mode, size, color).save(out, "PNG")
    return out.getvalue()


# ------------------------------------------------------------------ joints


def test_the_emulated_robot_is_ready(bench):
    state = bench.run(0.5)
    assert state["robot"] == {"connected": True, "where": "loopback", "emulated": True, "detail": "without the SDK",
                              "firmware": "", "error": ""}
    assert state["motors"] and state["joints"] == REST and state["move"] is None
    assert state["fps"] == pytest.approx(FPS, abs=0.2)


def test_joints_go_where_they_are_sent(bench):
    bench.engine.set_joints({"body": 45, "head": 99})
    state = bench.run(1.2)
    assert state["target"]["head"] == state["joints"]["head"] == 15     # its range
    assert state["joints"]["body"] == 45
    bench.engine.center()
    assert bench.run(1.2)["joints"] == REST
    for bad in ({"nose": 1}, {"head": "up"}, {"head": True}, {"head": float("inf")}):
        with pytest.raises(ValueError):
            bench.engine.set_joints(bad)


def test_the_page_shows_the_pose_a_raised_arm_will_have(bench):
    bench.engine.set_joints({"right_pitch": 170})
    state = bench.run(1.5)
    assert state["target"]["right_roll"] == state["joints"]["right_roll"] == 15
    bench.engine.set_joints({"right_pitch": 0})
    assert bench.run(1.5)["joints"] == REST


def test_a_real_robot_stays_limp_until_told(new_bench):
    robot = RealRobot({"body": 50, "left_pitch": 90})
    bench = new_bench(link=robot)
    state = bench.run(0.5)
    assert not state["motors"] and not any(motors for _, motors in robot.sent)
    assert state["joints"]["body"] == 50
    robot.at["body"] = 30                       # moved by hand
    bench.run(0.2)
    with pytest.raises(ValueError, match="motors are off"):
        bench.engine.play(Library().get("yes"))
    bench.engine.set_motors(True)
    bench.run(0.3)
    # It holds the position it was left in: nothing jumps.
    held = [pose for pose, motors in robot.sent if motors]
    assert held and all(p["body"] == 30 and p["left_pitch"] == 90 for p in held)
    bench.engine.set_motors(False)
    bench.run(0.1)
    assert robot.sent[-1][1] is False


def test_unplugged_and_plugged_in_again(new_bench):
    robot = RealRobot()
    bench = new_bench(link=robot)
    bench.engine.set_motors(True)
    bench.engine.play(Library().get("dance"))
    bench.run(0.5)
    robot.dead = True
    state = bench.run(0.1)
    assert state["robot"]["connected"] is False and state["robot"]["error"] == "the robot was unplugged"
    assert not state["motors"] and state["move"] is None and robot.closed
    bench.engine.set_motors(True)               # nothing to turn on
    assert not bench.run(0.1)["motors"]
    robot.dead = False
    assert not bench.run(1.0)["robot"]["connected"]
    state = bench.run(1.5)                      # it tries again every two seconds
    assert state["robot"]["connected"] and not state["motors"]


def test_no_robot_there():
    now = [0.0]
    tries = []

    def opener(where, library):
        tries.append(where)
        raise LinkError("no robot found")

    engine = Engine("usb", clock=lambda: now[0], opener=opener)
    for _ in range(3 * FPS):
        engine.tick(now[0])
        now[0] += 1 / FPS
    assert tries == ["usb", "usb"]
    assert engine.state()["robot"]["error"] == "no robot found"
    engine.connect("loopback")
    with pytest.raises(ValueError):
        engine.connect("bluetooth")
    engine.tick(now[0])
    assert tries[-1] == "loopback"


def test_it_goes_home_when_it_stops():
    robot = RealRobot()
    engine = Engine("usb", opener=lambda where, library: robot)
    engine.start()
    deadline = time.monotonic() + 5
    while not engine.state()["robot"]["connected"] and time.monotonic() < deadline:
        time.sleep(0.01)
    engine.set_motors(True)
    engine.set_joints({"body": 20})
    time.sleep(0.6)
    assert engine.state()["joints"]["body"] > 5
    engine.stop()
    assert robot.closed and robot.at == REST
    assert robot.sent[-1][1] is False                       # and lets go
    assert not robot.shown.any()                            # with the display dark


def test_it_rests_when_nobody_uses_it(monkeypatch):
    """As on a server all night. What it must not do is to keep somebody, or something, waiting."""
    monkeypatch.setattr("ebstudio.engine.REST_AFTER", 0.2)
    monkeypatch.setattr("ebstudio.engine.RESTING_FPS", 0.02)        # as good as none
    robot = PythonLink()
    engine = Engine("loopback", opener=lambda where, library: robot)

    def goes_on():
        frame, deadline = engine.frame, time.monotonic() + 5
        while engine.frame < frame + 4 and time.monotonic() < deadline:
            time.sleep(0.01)
        return engine.frame >= frame + 4

    def rests():
        for _ in range(20):
            frame = engine.frame
            time.sleep(0.25)
            if engine.frame == frame:
                return True
        return False

    engine.start()
    try:
        assert rests()
        turn = Move.from_dict({"title": "Turn", "loop": True, "keys": [{"t": 0, "joints": {"body": 0}}, {"t": 1, "joints": {"body": 9}}]})
        for begin, end in ((lambda: setattr(engine, "watching", 1), lambda: setattr(engine, "watching", 0)),
                           (lambda: engine.play(turn), engine.stop_move),
                           (lambda: engine.record(True), lambda: engine.record(False)),
                           (lambda: setattr(robot, "sending", 0.5), lambda: setattr(robot, "sending", None)),
                           (lambda: setattr(robot, "emulated", False), lambda: setattr(robot, "emulated", True))):
            begin()
            engine.attend()
            time.sleep(0.4)
            assert goes_on()
            end()
            assert rests()
        engine.connect("usb")
        engine.opener = lambda where, library: RealRobot()
        engine.attend()                                             # and it is there at once
        time.sleep(0.4)
        assert goes_on() and not engine.state()["robot"]["emulated"]
        engine.opener = lambda where, library: robot
        engine.connect("loopback")
        assert rests()
    finally:
        start = time.monotonic()
        engine.stop()
    assert time.monotonic() - start < 5 and engine.link is None


# ------------------------------------------------------------------- moves


def test_a_move_from_start_to_end(bench):
    bench.engine.set_joints({"left_roll": 12})
    bench.run(0.5)
    bench.engine.show("sad")
    bench.engine.play(Library().get("yes"))
    seen = [bench.run(ticks=1) for _ in range(round(2.0 * FPS))]
    heads = [s["joints"]["head"] for s in seen]
    assert max(heads) == pytest.approx(10, abs=0.6) and min(heads) == pytest.approx(-13, abs=0.6)
    assert {s["face"] for s in seen[5:30]} == {"happy"}     # the move's
    last = seen[-1]
    assert last["move"] is None and last["face"] == "sad"   # and then the one there was
    assert last["joints"] == {**REST, "left_roll": 12}      # a joint the move does not have stays


def test_it_goes_to_the_start_of_the_move_first(bench):
    bench.engine.set_joints({"body": -90, "left_pitch": 170})
    bench.run(1.5)
    bench.engine.play(Library().get("wave"))
    before = bench.engine.mover.at
    for _ in range(round(1.5 * FPS)):
        state = bench.run(ticks=1)
        now = bench.engine.mover.at
        for joint in ("body", "left_pitch", "right_pitch"):
            assert abs(now[joint] - before[joint]) <= joints.SPEED[joint] / FPS + 1e-6
        before = now
    assert 0.3 < state["move"]["t"] < 1.3


def test_loop_pause_seek_and_stop(bench):
    engine = bench.engine
    march = Library().get("march")
    engine.play(march)
    assert bench.run(3.0)["move"]["t"] < march.duration     # it repeats
    engine.pause()
    t = bench.run(0.1)["move"]["t"]
    assert bench.run(0.5)["move"]["t"] == t and bench.engine.state()["move"]["paused"]
    engine.pause(False)
    engine.seek(0.9)
    state = bench.run(0.35)
    assert state["move"]["t"] >= 0.9 or state["move"]["t"] < 0.3
    engine.stop_move()
    held = bench.run(0.1)
    assert held["move"] is None
    assert bench.run(0.5)["joints"] == pytest.approx(held["joints"], abs=8)
    engine.play(march, loop=False, start=1.1)
    assert bench.run(0.8)["move"] is None                   # once, from near its end


def test_moving_a_joint_ends_the_move(bench):
    bench.engine.play(Library().get("dance"))
    bench.run(0.6)
    bench.engine.set_joints({"head": 5}, soft=True)         # unless it is said softly
    assert bench.run(0.1)["move"]["name"] == "dance"
    bench.engine.set_joints({"head": 5})
    state = bench.run(0.5)
    assert state["move"] is None and state["joints"]["head"] == 5


def test_recording(bench):
    engine = bench.engine
    assert engine.state()["recording"] is None
    engine.record(True)
    engine.set_joints({"body": 30})
    state = bench.run(1.0)
    assert state["recording"] == pytest.approx(1.0, abs=0.1)
    engine.show("happy")
    bench.run(0.5)
    move = engine.record(False, "Turn")
    assert (move.name, move.title) == ("turn", "Turn")
    assert set(move.tracks) == {"body"} and move.pose(9)["body"] == 30
    assert [name for _, name in move.faces] == ["neutral", "happy"]
    with pytest.raises(ValueError, match="nothing"):
        engine.record(False)


# -------------------------------------------------------------------- face


def test_every_expression_is_different():
    pictures = {name: Face.portrait(name) for name in LOOKS}
    for name, image in pictures.items():
        assert image.shape == (240, 240, 3) and image.dtype == np.uint8
        assert 400 < (image.max(axis=2) > 128).sum() < 20000, name
        assert not image[:4].any() and not image[-4:].any()
    names = list(pictures)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            assert np.abs(pictures[a].astype(int) - pictures[b]).mean() > 0.35, (a, b)
    red, green, blue = pictures["love"].reshape(-1, 3).max(axis=0)
    assert red > 200 and green < 120


def lit(image):
    return (image.max(axis=2) > 128)


def test_the_eyes_look_blink_and_change():
    face = Face(seed=3)
    face.next_blink = 1e9

    def settle(t0):
        for i in range(20):
            image = face.render(t0 + i / 30)
        return image

    def middle(image):
        """Of the eye on the left of the display."""
        columns = lit(image).any(axis=0)
        start = int(np.argmax(columns))
        end = start + int(np.argmin(columns[start:]))
        ys, xs = np.nonzero(lit(image)[:, start:end])
        return start + xs.mean(), ys.mean()

    x0, y0 = middle(settle(1))
    face.look(1, 1)
    x1, y1 = middle(settle(2))
    assert x1 - x0 == pytest.approx(faces.GAZE_X, abs=2) and y1 - y0 == pytest.approx(faces.GAZE_Y, abs=2)
    face.look(-9, 0)                            # beyond the edge: as far as they go
    assert x0 - middle(settle(3))[0] == pytest.approx(faces.GAZE_X, abs=2)
    face.look(0, 0)
    wide = lit(settle(4)).sum()
    face.blink(5.0)
    assert lit(face.render(5.0 + faces.BLINK / 2)).sum() < 0.35 * wide
    assert lit(face.render(5.0 + faces.BLINK * 1.2)).sum() > 0.9 * wide
    # From one expression to the next there is no jump.
    face.show("surprised", 6.0)
    frames = [face.render(6.0 + i / 60).astype(int) for i in range(30)]
    assert max(np.abs(a - b).mean() for a, b in zip(frames, frames[1:])) < 12
    with pytest.raises(ValueError, match="unknown expression"):
        face.show("bored", 7.0)


def test_it_blinks_by_itself(bench):
    dark = 0
    for _ in range(12 * FPS):
        bench.run(ticks=1)
        dark += lit(bench.engine.image).sum() < 4000
    assert 1 <= dark <= 60


def test_an_expression_for_a_while(bench):
    bench.engine.show("happy")
    bench.engine.show("surprised", seconds=1)
    assert bench.run(0.5)["face"] == "surprised"
    state = bench.run(0.8)
    assert state["face"] == state["expression"] == "happy"
    with pytest.raises(ValueError):
        bench.engine.show("bored")


def test_the_eyes_colour_and_the_voice(bench):
    engine = bench.engine
    engine.set_color("#20ff40")
    assert bench.run(0.1)["color"] == "#20ff40"
    assert engine.image.reshape(-1, 3).max(axis=0).tolist() == [32, 255, 64]
    engine.show("love")                         # keeps its own
    bench.run(0.6)
    assert engine.image[..., 0].max() == 255
    engine.set_color(None)
    engine.show("neutral")
    bench.run(0.6)
    engine.face.next_blink = 1e9
    bench.run(0.5)
    quiet = lit(engine.image).sum()
    engine.speak(1.0)
    bench.run(0.1)
    assert lit(engine.image).sum() > quiet * 1.08
    bench.run(0.5)                              # nothing more is said
    assert lit(engine.image).sum() == pytest.approx(quiet, rel=0.05)
    for bad in ("red", "#12345", 7):
        with pytest.raises(ValueError):
            engine.set_color(bad)


def test_a_picture_on_the_display(bench):
    engine = bench.engine
    engine.show_picture(png())
    assert bench.run(0.1)["picture"]
    assert (engine.image == (200, 10, 10)).all()
    engine.show("happy")                        # an expression takes it away
    assert not bench.run(0.1)["picture"]
    engine.show_picture(png(), seconds=0.5)
    assert bench.run(0.3)["picture"] and not bench.run(0.5)["picture"]
    engine.show_picture(png((0, 0, 255, 0), mode="RGBA"))   # transparent: black
    bench.run(0.1)
    assert not engine.image.any()
    engine.clear_picture()
    assert not bench.run(0.1)["picture"]
    for bad in (b"", b"not an image", png()[:60]):
        with pytest.raises(ValueError):
            engine.show_picture(bad)


def test_an_animation_keeps_its_time():
    out = io.BytesIO()
    colors = [(255, 0, 0), (0, 255, 0), (0, 0, 255)]
    first, *rest = [Image.new("RGB", (240, 240), c) for c in colors]
    first.save(out, "GIF", save_all=True, append_images=rest, duration=[100, 200, 100], loop=0)
    picture = Picture(out.getvalue())
    shown = [tuple(picture.at(t)[120, 120]) for t in (0.0, 0.05, 0.15, 0.29, 0.35, 0.41, 0.75)]
    assert shown == [colors[i] for i in (0, 0, 1, 1, 2, 0, 2)]
    long = io.BytesIO()
    frames = [Image.new("L", (8, 8), i % 256) for i in range(400)]
    frames[0].save(long, "GIF", save_all=True, append_images=frames[1:], duration=20)
    assert len(Picture(long.getvalue()).frames) == 300          # and no more memory than that


# --------------------------------------------------------- what it notices


def test_it_answers_to_a_hand(bench):
    engine = bench.engine
    engine.set_joints({"body": 40, "right_pitch": 30})
    before = bench.run(2.5)
    assert before["senses"] == {"event": None, "count": 0, "held": False, "accel": [0, 0, 1], "gestures": True, "motion": True}
    for event, joint, way, gaze in (("left", "body", 1, (-1, 0)), ("right", "body", -1, (1, 0)), ("up", "head", 1, (0, -1)),
                                    ("down", "head", -1, (0, 1))):
        engine.notice(event)
        state = bench.run(0.7)
        assert (state["senses"]["event"], state["face"], state["expression"]) == (event, "curious", "neutral")
        assert way * (state["joints"][joint] - before["joints"][joint]) > 8, event
        assert engine.face.look_at == gaze
        state = bench.run(1.5)                              # and back to what it was
        assert (state["joints"], state["face"], state["move"]) == (before["joints"], "neutral", None)
    engine.notice("wave")
    state = bench.run(1.6)
    assert state["move"]["name"] == "wave" and state["face"] == "happy" and state["joints"]["right_pitch"] > 120
    assert bench.run(3)["joints"] == before["joints"]


def test_the_eyes_follow_a_finger_round(bench):
    for event, way in (("clockwise", 1), ("counterclockwise", -1)):
        bench.engine.notice(event)
        places = [bench.run(ticks=1) and bench.engine.face.look_at for _ in range(50)]
        top, side, bottom = (next(i for i, place in enumerate(places) if np.allclose(place, where, atol=0.01))
                             for where in ((0, -1), (way, 0), (0, 1)))
        assert top < side < bottom
        assert bench.run(1)["joints"] == REST


def test_who_uses_the_joints_comes_first(bench):
    engine = bench.engine
    dance = Library().get("dance")
    engine.play(dance, loop=True)
    engine.notice("wave")
    state = bench.run(0.5)
    assert state["move"]["name"] == "dance" and state["face"] == "happy"
    engine.stop_move()
    for _ in range(20):                                     # as a program that sends them all the time
        engine.set_joints({"body": 10})
        engine.notice("left")
        assert bench.run(0.1)["move"] is None
    bench.run(3)
    engine.notice("left")
    assert bench.run(0.3)["move"]["name"] == "reflex"
    engine.set_joints({"head": 5})                          # the user, in the middle of it
    state = bench.run(1)
    assert state["move"] is None and state["joints"]["head"] == 5
    engine.set_motors(False)
    bench.run(1.5)
    engine.notice("wave")
    state = bench.run(0.5)
    assert state["face"] == "happy" and state["move"] is None


def test_in_somebodys_hands(bench):
    engine = bench.engine
    engine.notice("wave")
    assert bench.run(0.6)["move"]["name"] == "wave"
    engine.notice("picked_up")
    state = bench.run(0.5)                                  # it stops waving: there are fingers there
    assert state["senses"]["held"] and state["face"] == "surprised" and state["move"] is None
    assert bench.run(1.5)["face"] == "curious"
    engine.notice("wave")
    state = bench.run(0.5)
    assert state["face"] == "happy" and state["move"] is None
    bench.run(3.5)
    # The eyes slide to the side that is lower: the display's left, on the robot's right.
    bench.link.senses["accel"] = [0.0, 0.8, 0.6]
    bench.run(0.2)
    x, y = engine.face.look_at
    assert x == -1 and y == pytest.approx(-0.4)
    engine.show("sad")                                      # one that was asked for stays
    assert bench.run(0.5)["face"] == "sad"
    engine.show("neutral")
    engine.notice("shaken")
    assert bench.run(0.5)["face"] == "dizzy"
    engine.notice("put_down")
    state = bench.run(0.5)
    assert not state["senses"]["held"] and state["face"] == "happy"
    assert bench.run(3)["face"] == "neutral"


def test_when_it_does_not_answer(new_bench):
    bench = new_bench()
    engine = bench.engine
    engine.reacts = False
    for event in ("picked_up", "wave"):
        engine.notice(event)
        state = bench.run(0.5)
        assert (state["senses"]["event"], state["face"], state["move"], state["reacts"]) == (event, "neutral", None, False)
    with pytest.raises(ValueError, match="does not notice 'sneeze'"):
        engine.notice("sneeze")
    engine.reacts = True
    bench.link.senses = {**bench.link.senses, "event": None, "count": 9, "held": False}      # a newer firmware's
    assert bench.run(0.5)["face"] == "neutral"
    robot = RealRobot()
    robot.senses["count"] = 7                               # what happened before nobody was there to see
    bench = new_bench(link=robot)
    assert bench.run(0.5)["face"] == "neutral"
    with pytest.raises(ValueError, match="only the emulated robot"):
        bench.engine.notice("wave")
    robot.senses = None                                     # the original firmware does not say
    assert bench.run(0.5)["senses"] is None


# -------------------------------------------------------------------- link


def test_the_robots_there_can_be(monkeypatch):
    monkeypatch.delenv("ELECTRONBOT_ROBOT", raising=False)
    monkeypatch.setattr(link, "sdk_library", lambda path=None: None)    # the SDK is not built
    assert link.open_link().where == "loopback" and link.open_link("loopback").emulated
    with pytest.raises(LinkError, match="not built"):
        link.open_link("usb")
    monkeypatch.setenv("ELECTRONBOT_ROBOT", "usb")
    with pytest.raises(LinkError, match="not built"):
        link.open_link()


def test_with_the_sdk():
    """The robot the SDK emulates gets what the engine sends, through the real protocol."""
    if link.sdk_library() is None:
        pytest.skip("the SDK library is not built")
    robot = link.SdkLink("loopback")
    try:
        now = [0.0]
        engine = Engine("loopback", clock=lambda: now[0], opener=lambda where, library: robot, seed=2)
        engine.set_joints({"body": -30, "left_pitch": 60})
        for _ in range(40):
            engine.tick(now[0])
            now[0] += 1 / FPS
        assert engine.state()["joints"]["body"] == -30 and engine.state()["joints"]["left_pitch"] == 60
        assert engine.state()["robot"]["detail"].startswith("electronbot-sdk ")
        robot.bot.wait()
        frame, extra = robot.bot.loopback_received()
        assert frame == engine.image.tobytes() and extra[0] == 1
        # If the Studio dies, the robot goes to rest a second later.
        assert extra[25:27] == bytes([0xEB, round(10 * link.HOLD)])
        assert engine.state()["trouble"] == {}
        robot.bot.health = lambda: {"blocked": [3], "missing": [1, 6], "parked": False}
        engine.tick(now[0])
        assert engine.state()["trouble"] == {"left_pitch": "blocked", "head": "missing", "body": "missing"}
        engine.notice("picked_up")
        for _ in range(3):
            engine.tick(now[0])
            now[0] += 1 / FPS
        assert engine.state()["senses"]["event"] == "picked_up" and engine.state()["senses"]["held"]
        assert set(REFLEXES) == set(sdk.module("electronbot").EVENTS[1:])
        robot.bot.health = lambda: None         # the original firmware
        engine.tick(now[0])
        assert engine.state()["trouble"] == {}
        with pytest.raises(LinkError):
            link.SdkLink("usb:FFFF:FFFF")
    finally:
        robot.close()


def test_a_move_that_only_has_a_face(bench):
    bench.engine.play(Move.from_dict({"title": "x", "keys": [{"t": 0, "face": "wink"}, {"t": 0.5, "face": "love"}]}))
    assert bench.run(0.3)["face"] == "wink"
    assert bench.run(0.6)["face"] == "neutral"


def test_cards(bench):
    engine = bench.engine
    engine.show_card(2.0, text="14:30", title="terça", icon="clock")
    state = bench.run(1.0)
    assert state["picture"] and lit(engine.image).sum() > 1500
    assert not bench.run(1.5)["picture"]
    pictures = [cards.card(icon=name) for name in cards.ICONS]
    assert all(lit(p).sum() > 1000 for p in pictures)
    assert (cards.card(icon="bell", color="#ff0000").reshape(-1, 3).max(axis=0) == [255, 0, 0]).all()
    # Whatever the words, they stay on the round display.
    far = np.hypot(*np.meshgrid(np.arange(240) - 119.5, np.arange(240) - 119.5)) > 116
    for text, title in (("12", ""), ("Uma reunião muito, muito comprida que não cabe de jeito nenhum aqui, nem em letras pequenas", "e o título também não cabe"),
                        ("Pneumoultramicroscopicossilicovulcanoconiótico", ""), ("", "só o título"), ("a b c d e f g", "")):
        for icon in ("", "bell"):
            image = cards.card(text=text, title=title, icon=icon)
            assert lit(image).any() and not lit(image)[far].any(), text
    for bad in ({"icon": "unicorn"}, {"text": "x", "color": "red"}, {"text": "x", "color": "#12345g"}):
        with pytest.raises(ValueError):
            engine.show_card(**bad)


def test_cards_without_a_font_with_accents(monkeypatch):
    monkeypatch.setattr(cards, "font_file", lambda: None)
    cards.font.cache_clear()
    try:
        assert cards.writable("Reunião às 3") == "Reuniao as 3"
        assert lit(cards.card(text="Reunião", title="às 3", icon="calendar")).sum() > 1500
    finally:
        cards.font.cache_clear()
