"""The clips for the robot's card: their names, what they are made from, and the card itself."""
import io
import threading
import time

import numpy as np
import pytest
from PIL import Image

from ebstudio import clips, link, sdk
from ebstudio.engine import CLIP_SECONDS, Engine
from ebstudio.faces import Face
from ebstudio.link import CardError, PythonLink
from ebstudio.reflexes import REFLEXES

ebclip = sdk.module("ebclip")


def plain(color):
    return np.full((240, 240, 3), color, np.uint8)


def gif(colors, ms=100):
    pictures = [Image.new("RGB", (120, 90), color) for color in colors]
    out = io.BytesIO()
    pictures[0].save(out, "GIF", save_all=True, append_images=pictures[1:], duration=ms)
    return out.getvalue()


@pytest.fixture
def robot():
    """The one the SDK emulates."""
    if link.sdk_library() is None:
        pytest.skip("the SDK library is not built")
    robot = link.SdkLink("loopback")
    yield robot
    robot.close()


# ------------------------------------------------------------------ names


NAMES = {
    "wave.ebc": "wave", "Wave.EBC": "wave", "wave-2.ebc": "wave", "wave 2.ebc": "wave", "wave2.ebc": "wave", "up (old).ebc": "up",
    "picked_up.ebc": "picked_up", "waves.ebc": None, "wave_2.ebc": None, "party.ebc": None, "my wave.ebc": None, "upside.ebc": None,
}


def test_what_a_name_is_for():
    assert {name: clips.event_of(name) for name in NAMES} == NAMES
    assert all(clips.event_of(event + ".ebc") == event for event in REFLEXES)


def test_a_name_for_each_clip():
    for event, title, taken, name in (
            ("wave", "party.gif", [], "wave.ebc"),
            ("wave", "party.gif", ["WAVE.ebc", "wave-3.ebc"], "wave-2.ebc"),
            (None, "Férias na praia!.MOV", [], "Ferias na praia.ebc"),
            (None, "Férias na praia!.MOV", ["ferias NA praia.ebc"], "Ferias na praia-2.ebc"),
            (None, "wave.gif", [], "my wave.ebc"),                      # or it would be its answer to a wave
            (None, "up.up.gif", [], "my up.up.ebc"),
            (None, r"C:\pictures\..\.hidden.png", [], "hidden.ebc"),
            (None, "日本.png", [], "clip.ebc"),
            (None, "", ["clip.ebc", "clip-2.ebc"], "clip-3.ebc"),
            (None, "x" * 300 + ".png", [], "x" * 40 + ".ebc")):
        assert clips.name_for(event, title, taken) == name
        assert clips.event_of(name) == event


def test_the_robot_reads_the_names_the_same(robot):
    clip = ebclip.encode([plain((9, 9, 9))], [500])
    for name in NAMES:
        robot.send_clip(name, clip)
    assert {c["name"]: c["event"] for c in robot.clips()} == {
        name: event for name, event in NAMES.items() if name != "wave.ebc"}         # the same file as Wave.EBC
    for title in ("a" * 300, "ç~^´`!@#$%&*()_+ -.", "...", "  x  "):
        robot.send_clip(clips.name_for(None, title, []), clip)


# ------------------------------------------------------------ what is in one


def test_an_expression_joins_the_usual_one():
    usual = Face.portrait("neutral").astype(int)
    clip = ebclip.decode(clips.from_expression("love"))
    assert sum(clip.milliseconds) == 4000 and clip.times == 1
    middle = clip.pictures[len(clip.pictures) // 2].astype(int)
    assert (middle[..., 0] - middle[..., 1] > 100).sum() > 1500                     # red hearts
    # It leaves it and comes back to it little by little.
    unlike = [(np.abs(picture.astype(int) - usual).max(axis=2) > 60).mean() for picture in clip.pictures]
    assert 0 < unlike[0] < 0.04 and unlike[60] > 0.1 and unlike[-3] < 0.02 and unlike[-1] < 0.02
    green = ebclip.decode(clips.from_expression("happy", (0, 255, 0))).pictures[60]
    assert green[..., 1].max() == 255 and green[..., 0].max() == green[..., 2].max() == 0


def test_from_a_file(tmp_path):
    path = tmp_path / "file"
    path.write_bytes(gif([(255, 0, 0), (0, 0, 255)], 700))
    clip = ebclip.decode(clips.from_file(path))
    assert clip.milliseconds == [700, 700] and (clip.pictures[1] == (0, 0, 255)).all()
    ready = clips.from_pictures([plain((0, 255, 0))], [900])
    path.write_bytes(ready)
    assert clips.is_clip(ready) and clips.from_file(path) == ready
    path.write_bytes(ready[:-1])
    with pytest.raises(ValueError, match="^a clip cut short$"):
        clips.from_file(path)
    path.write_bytes(b"nothing to see")
    with pytest.raises(ValueError) as e:
        clips.from_file(path)
    assert str(tmp_path) not in str(e.value) and len(str(e.value).splitlines()) == 1


def test_a_conversion_ends_with_the_studio(tmp_path, monkeypatch):
    (tmp_path / "ebclip.py").write_text("import time\ntime.sleep(60)")
    monkeypatch.setattr(clips.sdk, "FOLDER", tmp_path)
    stop = threading.Event()
    stop.set()
    since = time.monotonic()
    with pytest.raises(ValueError, match="could not be converted"):
        clips.from_file(tmp_path / "file", stop)
    assert time.monotonic() - since < 20


# ----------------------------------------------------------------- the card


def test_the_card(bench):
    engine = bench.engine
    there = engine.card()
    assert there["clips"] == [] and there["note"] == "" and there["card"]["free"] == there["card"]["size"] > 1024
    clip = ebclip.encode([plain((250, 0, 0)), plain((0, 0, 250))], [1000, 60_000])
    assert engine.keep(clip, "wave", "party.gif", show=True) == "wave.ebc"
    assert engine.keep(clip, None, "wave.gif") == "my wave.ebc"
    assert engine.card()["clips"] == [{"name": "wave.ebc", "size": len(clip), "event": "wave"},
                                      {"name": "my wave.ebc", "size": len(clip), "event": None}]
    assert engine.card()["card"]["free"] == there["card"]["free"] - 2 * -(-len(clip) // 1024)
    # The display shows how the first one begins, and then the face again.
    assert bench.run(0.5)["picture"] and (engine.image[..., 0] > 240).all()
    bench.run(1.0)
    assert (engine.image[..., 2] > 240).all()
    assert not bench.run(CLIP_SECONDS)["picture"]
    engine.forget("wave.ebc")
    assert [c["name"] for c in engine.card()["clips"]] == ["my wave.ebc"]
    with pytest.raises(CardError, match="no such clip"):
        engine.forget("wave.ebc")
    bench.link.card = lambda: {"size": 8, "free": 0}
    with pytest.raises(CardError) as e:
        engine.keep(clip, None, "")
    assert e.value.note == "card_full" and engine.sending() is None


def test_what_the_display_shows_now(bench):
    engine = bench.engine
    engine.show("love")
    bench.run(0.5)
    assert engine.showing() == clips.from_expression("love")
    engine.show_card(2.0, text="14:30")
    bench.run(1.0)
    shown = ebclip.decode(engine.showing())
    assert len(shown.pictures) == 1 and np.array_equal(shown.pictures[0], ebclip.from_565(ebclip.to_565(engine.image)))
    picture = gif([(0, 200, 0), (200, 0, 0)])
    engine.show_picture(picture)
    assert engine.showing() == picture              # all of it, and not only what was shown
    clip = ebclip.encode([plain((250, 0, 0))], [9000])
    engine.keep(clip, None, "", show=True)
    assert engine.showing() == clip


def test_with_no_card_or_no_robot(new_bench, robot, monkeypatch):
    electronbot = sdk.module("electronbot")
    engine = new_bench(link=robot).engine
    for code, note in ((electronbot.ERR_NO_CARD, "no_card"), (electronbot.ERR_NOT_SUPPORTED, "old_firmware")):
        def fail(*args):
            raise electronbot.RobotError(code, "no")
        monkeypatch.setattr(robot.bot, "card", fail)
        assert engine.card() == {"card": None, "clips": [], "note": note}

    def broken(*args):
        raise electronbot.RobotError(electronbot.ERR_CARD, "the card does not answer")
    monkeypatch.setattr(robot.bot, "card", broken)
    with pytest.raises(CardError, match="does not answer"):
        engine.card()
    engine.link = None
    assert engine.card()["note"] == "no_robot" and engine.sending() is None
    with pytest.raises(CardError, match="no robot"):
        engine.keep(b"", None, "")


def test_frames_go_on_meanwhile(robot):
    """A large clip and thirty frames, through the real protocol, and the clip gets there."""
    engine = Engine("loopback", opener=lambda where, library: robot, seed=1)
    noise = [np.random.default_rng(i).integers(0, 256, (240, 240, 3), np.uint8) for i in range(24)]
    clip = ebclip.encode(noise, [100] * len(noise))
    names = []
    sender = threading.Thread(target=lambda: names.append(engine.keep(clip, "near", "")))
    engine.tick(0.0)
    sender.start()
    seen = []
    for i in range(1, 31):
        engine.tick(i / 30)
        seen.append(engine.sending())
    sender.join(20)
    assert names == ["near.ebc"] and engine.state()["robot"]["connected"]
    assert engine.card()["clips"] == [{"name": "near.ebc", "size": len(clip), "event": "near"}]
    assert all(part is None or 0 <= part <= 1 for part in seen) and engine.sending() is None


def test_closing_ends_what_was_on_its_way(robot):
    clip = ebclip.encode([plain((1, 2, 3))], [1000]) + bytes(4_000_000)
    ended = []

    def send():
        try:
            while True:
                robot.send_clip("large.ebc", clip)
        except CardError as e:
            ended.append(e)
    sender = threading.Thread(target=send, daemon=True)
    sender.start()
    time.sleep(0.1)
    robot.close()                       # it does not wait for the rest
    sender.join(10)
    assert len(ended) == 1 and not robot.talking
    assert robot.sending is None
    with pytest.raises(CardError):
        robot.card()
    robot.close()                       # once more does no harm


def test_it_is_not_closed_under_who_uses_it(robot, monkeypatch):
    """A call of another thread ends a little after the robot is disconnected."""
    order, gone = [], threading.Event()

    class Bot:
        def disconnect(self):
            gone.set()

        def close(self):
            order.append("closed")

        def send_clip(self, name, data):
            gone.wait(10)
            time.sleep(0.2)
            order.append("sent")

    with monkeypatch.context() as patch:
        patch.setattr(robot, "bot", Bot())
        sender = threading.Thread(target=robot.send_clip, args=("wave.ebc", b""))
        sender.start()
        while not robot.talking:
            time.sleep(0.01)
        robot.close()
        sender.join(10)
    assert order == ["sent", "closed"]


def test_the_stand_ins_card_is_as_large(robot):
    assert PythonLink().card() == robot.card()
