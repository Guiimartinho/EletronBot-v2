"""Moves: their curves, their files, the built-in ones, and recordings."""
import json
import math
import random

import numpy as np
import pytest

from ebstudio import joints, moves
from ebstudio.moves import Library, Move, MoveError, Track, from_recording, slug

NOD = {"title": "Nod", "keys": [{"t": 0, "joints": {"head": 0}, "face": "happy"}, {"t": 0.5, "joints": {"head": 10}},
                                {"t": 1.0, "joints": {"head": 0}}]}


def test_a_curve_goes_through_its_points_and_never_beyond():
    rng = random.Random(7)
    for _ in range(50):
        t, points = 0.0, []
        for _ in range(rng.randint(1, 8)):
            points.append((t, rng.uniform(-90, 90)))
            t += rng.uniform(0.05, 1.5)
        track = Track(points)
        for at, value in points:
            assert track.at(at) == pytest.approx(value)
        for (t0, v0), (t1, v1) in zip(points, points[1:]):
            for i in range(21):
                assert min(v0, v1) - 1e-9 <= track.at(t0 + (t1 - t0) * i / 20) <= max(v0, v1) + 1e-9
        assert track.at(-1) == points[0][1] and track.at(1e6) == points[-1][1]
        if len(points) > 1:
            times = np.linspace(0, points[-1][0], 50)
            assert track.values(times) == pytest.approx([track.at(t) for t in times])


def test_a_curve_does_not_stop_at_a_key_on_the_way():
    track = Track([(0, 0), (1, 30), (2, 60)])
    assert (track.at(1.01) - track.at(0.99)) / 0.02 == pytest.approx(30, rel=0.05)
    assert track.at(0.001) < 0.001          # but it starts at rest


def test_a_move():
    move = Move.from_dict(NOD)
    assert (move.name, move.title, move.duration, move.loop) == ("nod", "Nod", 1.0, False)
    assert move.pose(0.5) == {"head": 10}
    assert move.face(0) == move.face(0.9) == "happy"
    assert Move.from_dict(json.loads(json.dumps(move.to_dict()))).to_dict() == move.to_dict()


def test_a_move_starts_at_zero_whatever_its_first_key():
    move = Move.from_dict({"title": "x", "keys": [{"t": 5, "joints": {"head": 5}}, {"t": 4, "joints": {"head": 1}}]})
    assert [k["t"] for k in move.keys] == [0, 1]
    assert move.pose(0) == {"head": 1}


@pytest.mark.parametrize("change, words", [
    ({"keys": []}, "needs `keys`"),
    ({"keys": "x"}, "needs `keys`"),
    ({"format": 2}, "unknown move format"),
    ({"name": "../up"}, "bad name"),
    ({"name": "Nod"}, "bad name"),
    ({"keys": [{"t": 0, "joints": {"head": 16}}]}, "its range is -15 to 15"),
    ({"keys": [{"t": 0, "joints": {"nose": 1}}]}, "no joint 'nose'"),
    ({"keys": [{"t": 0, "joints": {"head": "up"}}]}, "not a number"),
    ({"keys": [{"t": 0, "joints": {"head": math.nan}}]}, "not a number"),
    ({"keys": [{"t": -1, "joints": {}}]}, "a time from 0"),
    ({"keys": [{"t": True, "joints": {}}]}, "a time from 0"),
    ({"keys": [{"t": 0, "joints": [1]}]}, "must be an object"),
    ({"keys": [{"t": 0, "face": "bored"}]}, "no expression 'bored'"),
    ({"keys": [{"t": 0}, {"t": 0}]}, "two keys at 0 s"),
    ({"keys": [7]}, "is not an object"),
    ({"keys": [{"t": 0}] * 5001}, "too many keys"),
])
def test_what_is_wrong_with_a_move(change, words):
    with pytest.raises(MoveError, match=words.replace("(", r"\(")):
        Move.from_dict({**NOD, **change})
    with pytest.raises(MoveError):
        Move.from_dict([])


def test_slug():
    assert slug("Olá, Mundo!") == "ola-mundo"
    assert slug("  --  ") == slug("你好") == "move"
    assert len(slug("a" * 200)) == 64
    assert moves.NAME.match(slug("a" * 63 + " b"))


def test_the_built_in_moves():
    """Each goes from a pose to itself within the joints' speeds, with raised arms open: the
    robot does exactly what the file says."""
    names = [m.name for m, own in Library().all() if not own]
    assert {"wave", "yes", "no", "dance", "celebrate", "hug", "sleep"} <= set(names)
    for name in names:
        move = Library().get(name)
        path = moves.BUILT_IN / f"{name}.json"
        assert json.loads(path.read_text(encoding="utf-8"))["name"] == name
        assert move.face(0), f"{name} says no expression"
        assert move.pose(0) == move.pose(move.duration), name
        before, n = move.pose(0), round(move.duration * 240)
        for i in range(1, n + 1):
            pose = move.pose(move.duration * i / n)
            for joint, angle in pose.items():
                assert abs(angle - before[joint]) * n / move.duration <= joints.SPEED[joint], (name, joint)
            for roll, pitch in joints.ARMS:
                assert pose.get(roll, 0) >= joints.min_roll(pose.get(pitch, 0)) - 1e-9, (name, i)
            before = pose


def test_the_library(tmp_path):
    library = Library(tmp_path / "moves")
    built_in = len(library.all())
    library.save(Move.from_dict(NOD))
    assert library.get("nod").title == "Nod"
    assert [(m.name, own) for m, own in library.all() if own] == [("nod", True)]
    # A broken file is left out, and does not hide the others.
    (tmp_path / "moves" / "broken.json").write_text("{", encoding="utf-8")
    (tmp_path / "moves" / "Bad Name.json").write_text(json.dumps(NOD), encoding="utf-8")
    assert len(library.all()) == built_in + 1
    # A move of the user's with a built-in one's name takes its place, until it is deleted.
    library.save(Move.from_dict({**NOD, "name": "wave", "title": "My wave"}))
    assert library.get("wave").title == "My wave" and len(library.all()) == built_in + 1
    library.delete("wave")
    assert library.get("wave").title == "Wave"
    with pytest.raises(KeyError):
        library.delete("wave")
    with pytest.raises(KeyError):
        library.get("nothing")
    for name in ("../nod", "a/b", "", "C:x"):
        with pytest.raises(MoveError):
            library.delete(name)
    with pytest.raises(MoveError):
        Library().save(Move.from_dict(NOD))


def test_a_recording_keeps_what_matters():
    rest = dict.fromkeys(joints.NAMES, 0.0)
    samples = []
    for i in range(121):
        t = i / 30
        samples.append((50 + t, {**rest, "body": 40 * math.sin(t * 1.5)}, "happy" if t < 2 else "sad"))
    move = from_recording(samples, "Recorded")
    assert move.duration == pytest.approx(4)
    assert set(move.tracks) == {"body"}                     # the others did not move
    assert len(move.keys) < 40
    assert [f for _, f in move.faces] == ["happy", "sad"]
    assert max(abs(move.pose(t - 50)["body"] - p["body"]) for t, p, _ in samples) < 1.15
    with pytest.raises(MoveError, match="nothing"):
        from_recording(samples[:1])
    long = [(i / 30, {**rest, "head": 15 * math.sin(i / 9), "left_pitch": 80 + 70 * math.sin(i / 31)}, "neutral")
            for i in range(9000)]
    move = from_recording(long)                             # five minutes
    assert len(move.keys) < 3000
    assert max(abs(move.pose(t)[j] - p[j]) for t, p, _ in long[::7] for j in ("head", "left_pitch")) < 1.15
    still = from_recording([(0, rest, "neutral"), (1, rest, "neutral"), (2, rest, "neutral")])
    assert still.tracks == {} and still.duration == 2
