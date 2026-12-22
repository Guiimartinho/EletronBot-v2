"""The joints' ranges, speeds and the rule for raised arms."""
import math
import random

import pytest

from ebstudio import joints
from ebstudio.joints import LIMITS, NAMES, SPEED, Mover, max_pitch, min_roll, safe

DT = 1 / 30


def test_the_table_is_the_animations():
    """4.CAD-Model/animation/motion.py has the same joints, checked against the firmware."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "4.CAD-Model/animation"))
    import motion
    assert LIMITS == motion.LIMITS
    assert NAMES == motion.Pose._fields
    # The arm is open enough wherever the animation asks for it, and by then as open.
    assert joints.RAISING < motion.RAISED_PITCH < joints.RAISED
    assert min_roll(joints.RAISED) == motion.RAISED_MIN_ROLL


def test_ranges():
    assert joints.clamp_joint("head", 99) == 15
    assert joints.clamp_joint("left_pitch", -99) == -20
    with pytest.raises(ValueError):
        joints.clamp_joint("head", float("nan"))


def test_a_raised_arm_is_open():
    assert min_roll(0) == min_roll(125) == 0
    assert min_roll(135) == min_roll(180) == 15
    for roll in (0, 3, 7.5, 14.9, 15, 30):
        assert min_roll(max_pitch(roll)) <= roll + 1e-9
    assert safe({"left_pitch": 180})["left_roll"] == 15
    assert safe({"left_pitch": 180, "left_roll": 25})["left_roll"] == 25
    assert safe({"left_pitch": 90})["left_roll"] == 0


@pytest.mark.parametrize("follow", [False, True])
def test_any_target_is_safe(follow):
    """Whatever the targets, the joints stay in range, under their speeds, and a raised
    arm open."""
    rng = random.Random(4)
    mover = Mover()
    before = dict(mover.at)
    target = {}
    for tick in range(6000):
        if tick % rng.choice((3, 10, 40)) == 0:
            target = {n: rng.uniform(LIMITS[n][0] - 30, LIMITS[n][1] + 30) for n in NAMES if rng.random() < 0.8}
        now = mover.step(target, DT, follow)
        for name in NAMES:
            assert LIMITS[name][0] <= now[name] <= LIMITS[name][1]
        for name in ("head", "body", "left_pitch", "right_pitch"):
            assert abs(now[name] - before[name]) <= SPEED[name] * DT + 1e-6
        for roll, pitch in joints.ARMS:
            assert now[roll] >= min_roll(now[pitch]) - 1e-9
        before = now


def test_it_arrives_and_stays():
    mover = Mover()
    target = {"head": -15, "left_roll": 0, "left_pitch": 180, "right_roll": 30, "right_pitch": -20, "body": 90}
    path = [mover.step(target, DT) for _ in range(60)]
    assert mover.still(target)
    assert path[-1] == {**target, "left_roll": 15}      # up there, not closed
    assert path[-1] == path[-5]
    # It starts and stops gently: the first and last steps are small, those between are not.
    body = [b["body"] - a["body"] for a, b in zip([{"body": 0}] + path, path)]
    moving = [s for s in body if s > 1e-9]
    assert moving[0] < 0.5 * max(moving) and moving[-1] < 0.5 * max(moving)
    assert max(body) == pytest.approx(SPEED["body"] * DT, rel=0.01)


def test_the_arm_opens_before_it_goes_up_and_closes_after():
    mover = Mover()
    up = [mover.step({"left_pitch": 180, "left_roll": 0}, DT) for _ in range(40)]
    assert up[-1]["left_pitch"] == 180
    down = [mover.step({"left_pitch": 0, "left_roll": 0}, DT) for _ in range(40)]
    assert down[-1]["left_pitch"] == 0 and down[-1]["left_roll"] == 0
    for pose in up + down:
        assert pose["left_roll"] >= min_roll(pose["left_pitch"]) - 1e-9


def test_a_short_step_does_not_overshoot():
    mover = Mover()
    for goal in (0.3, -0.2, 0.05, 8, 7.9):
        path = [mover.step({"head": goal}, DT)["head"] for _ in range(40)]
        assert path[-1] == pytest.approx(goal, abs=1e-9)
        assert all(math.copysign(1, p - goal) == math.copysign(1, path[0] - goal) or abs(p - goal) < 0.35 for p in path)


def test_moved_by_hand():
    mover = Mover()
    mover.jump({"body": 40, "head": -99})
    assert mover.at["body"] == 40 and mover.at["head"] == -15
    assert abs(mover.step({"body": 40}, DT)["body"] - 40) < 1e-9
