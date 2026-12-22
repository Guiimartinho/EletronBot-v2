"""Tests for the animation (4.CAD-Model/animation): the joints move as the firmware lets them,
the mechanism moves as the parts do, and every part gets to its place. Drawing needs
Blender, so it is not tested here.

Run from the repository root:
    python -m pytest 4.CAD-Model/tests -v
"""
import math
import re
import struct
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

CAD = Path(__file__).resolve().parents[1]
REPO = CAD.parent
EXPORT = REPO / "legacy" / "4.CAD-Model" / "ElectronBot_STLs.zip"
JOINTS_C = REPO / "2.Firmware" / "electronbot-zephyr" / "src" / "joints.c"

sys.path.insert(0, str(CAD / "animation"))

import motion  # noqa: E402
import render  # noqa: E402

TIMES = np.arange(0, motion.duration() + 1, 0.01)
REST = motion.Pose()


def firmware_joints():
    """(servo_min, servo_max, model_min, model_max) of j1 to j6, from the firmware."""
    row = re.compile(r'\{ "[^"]+",\s*0x\w+ >> 1' + r",\s*(-?[\d.]+)f" * 4)
    return [tuple(map(float, m.groups())) for m in row.finditer(JOINTS_C.read_text(encoding="utf-8"))]


def at(matrix, point):
    return (matrix @ np.append(np.asarray(point, float), 1.0))[:3]


# ------------------------------------------------------------------- joints


def test_the_joints_have_the_firmwares_ranges():
    table = firmware_joints()
    assert len(table) == 6
    assert [j[2:] for j in table] == list(motion.LIMITS.values())
    assert motion.Pose._fields == tuple(motion.LIMITS)


def test_the_poses_stay_in_range_and_reach_both_ends():
    poses = np.array([motion.pose(t) for t in TIMES])
    lo, hi = np.array(list(motion.LIMITS.values())).T
    assert np.all(poses >= lo) and np.all(poses <= hi)
    assert np.allclose(poses.min(0), lo) and np.allclose(poses.max(0), hi)


def test_a_raised_arm_is_opened_enough_to_clear_the_head():
    for t in TIMES:
        p = motion.pose(t)
        for roll, pitch in ((p.left_roll, p.left_pitch), (p.right_roll, p.right_pitch)):
            assert pitch <= motion.RAISED_PITCH or roll >= motion.RAISED_MIN_ROLL, f"at {t:.2f} s"


# ---------------------------------------------------------------- mechanism


def test_at_rest_every_part_is_where_the_cad_model_has_it():
    for name, m in motion.links(REST).items():
        assert np.allclose(m, np.eye(4)), name


def test_positive_angles_go_the_way_the_joint_table_says():
    front = (0.0, -20.0, 41.0)                                # the display
    assert at(motion.links(REST._replace(head=10))["head"], front)[2] > front[2]        # looks up
    assert at(motion.links(REST._replace(body=30))["head"], front)[0] < 0               # to its right

    tip = motion.SHOULDER - 25 * motion.C                     # of the hanging left arm
    raised = at(motion.links(REST._replace(left_pitch=90))["left_arm"], tip)
    assert raised[1] < tip[1] - 20 and raised[2] > tip[2] + 20                            # forward and up
    assert at(motion.links(REST._replace(left_roll=30))["left_arm"], tip)[0] > tip[0] + 8  # outwards


def test_the_right_arm_mirrors_the_left_one():
    left = motion.links(REST._replace(left_roll=20, left_pitch=50))
    right = motion.links(REST._replace(right_roll=20, right_pitch=50))
    p = np.array([30.0, -5.0, -10.0])
    for part in ("shoulder", "arm", "rod", "gear16", "lever"):
        a = at(left[f"left_{part}"], p)
        b = at(right[f"right_{part}"], p * (-1, 1, 1))
        assert np.allclose(a * (-1, 1, 1), b), part


def test_the_push_rod_moves_as_far_as_the_roll_servo_turns():
    """30 degrees of roll push the screw 2 mm; the lever then turns 11 degrees, the servo's
    range in the firmware 12."""
    assert motion.push_rod_travel(30) == pytest.approx(2.0)
    servo_min, servo_max = firmware_joints()[1][:2]
    assert motion.lever_angle(30) == pytest.approx(servo_max - servo_min, abs=1.0)


def test_the_push_rod_keeps_pushing_the_arm_shell():
    """The pin on the shell and the screw move together along the shoulder's axis."""
    pin = motion.SHOULDER + motion.PIN[0] * motion.A + motion.PIN[1] * motion.C
    for roll in (0, 10, 20, 30):
        for pitch in (0, 120):
            m = motion.links(REST._replace(left_roll=roll, left_pitch=pitch))
            gap = at(m["left_arm"], pin) - at(m["left_rod"], pin)
            assert abs(gap @ motion.A) < 0.01
            assert np.linalg.norm(gap) < 0.6                  # the pin swings a little


def test_the_gears_turn_by_their_teeth():
    m = motion.links(REST._replace(left_pitch=40))
    cos = lambda r: math.degrees(math.acos((np.trace(r[:3, :3]) - 1) / 2))  # noqa: E731
    assert cos(m["left_shoulder"]) == pytest.approx(40)
    assert cos(m["left_gear16"]) == pytest.approx(40 * 12 / 16)
    # Opposite ways: they mesh.
    axis = lambda r: np.array([r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1]])  # noqa: E731
    assert axis(m["left_shoulder"]) @ axis(m["left_gear16"]) < 0


# ----------------------------------------------------------------- assembly


def test_every_part_has_a_model_and_a_place():
    names = [p.name for p in motion.PARTS]
    assert len(names) == len(set(names))
    assert set(names) == set(render.BODIES) | set(render.BOARD_GLB) | {"glass"}
    sides = {f"left_{k}" for k in motion.left_arm(0, 0)} | {"base", "body", "head"}
    for p in motion.PARTS:
        assert (f"left_{p.link}" if p.both and p.link != "body" else p.link) in sides, p.name


def test_every_part_arrives_before_the_robot_moves():
    for p in motion.PARTS:
        way, opacity = motion.arrival(p, motion.INTRO + p.start - 0.01)
        assert opacity == 0
        assert np.linalg.norm(way[:3, 3]) > 20
        way, opacity = motion.arrival(p, motion.INTRO + motion.MOVES)
        assert np.allclose(way, np.eye(4)) and opacity == 1, p.name


def test_a_servo_drive_is_in_its_servo_before_the_servo_moves():
    parts = {p.name: p for p in motion.PARTS}
    drives = [p for p in motion.PARTS if p.dock is not None]
    assert sum(2 if p.both else 1 for p in drives) == 6                    # one per joint
    for drive in drives:
        servo = parts[drive.name.replace("-drive", "-servo")]
        for t, apart in ((drive.start, 15), (drive.start + drive.hold, 0)):
            a, b = (motion.arrival(p, motion.INTRO + t)[0][:3, 3] for p in (drive, servo))
            assert np.linalg.norm(a - b) == pytest.approx(apart, abs=0.05), drive.name


def test_the_head_board_shows_its_components_then_the_display():
    board = next(p for p in motion.PARTS if p.name == "head-board")
    display, parts = (0.0, -20.0, 41.0), (0.0, -16.0, 41.0)      # its two sides, Y towards the back
    waiting = motion.arrival(board, motion.INTRO + board.start + board.hold)[0]
    assert at(waiting, parts)[1] < at(waiting, display)[1]
    placed = motion.arrival(board, motion.INTRO + board.start + board.hold + motion.FLIGHT)[0]
    assert np.allclose(placed, np.eye(4))


def test_the_film_loops():
    first, last = 0.0, motion.duration()
    assert motion.pose(first) == motion.pose(last) == REST
    assert motion.camera(first) == pytest.approx(motion.camera(last))
    assert motion.caption(first) == motion.caption(last - 0.01)
    assert motion.shell_opacity(first) == motion.shell_opacity(last) == 1
    eyes = {"gaze": (0.0, 0.0), "openness": 1.0, "mood": "neutral"}
    for t in (first, last):
        shown = {**eyes, **motion.face(t)}
        assert shown["gaze"] == pytest.approx((0, 0)) and shown["openness"] == 1 and shown["mood"] == "neutral"
        for p in motion.PARTS:
            way, opacity = motion.arrival(p, t)
            assert np.allclose(way, np.eye(4)) and opacity == 1, p.name
    # In between, the robot comes fully apart before the assembly starts.
    assert all(motion.arrival(p, motion.INTRO - 0.01)[1] == 0 for p in motion.PARTS)


def test_the_kicad_boards_sit_where_the_cad_model_has_its_boards():
    """The centre of two parts per board, in the GLB (mm) and in the CAD assembly."""
    centres = {
        "head-board": [((139.7, 1.95, 104.6), (8.8, -17.2, 42.4)),     # microSD socket
                       ((158.3, 1.91, 102.7), (-9.8, -17.3, 44.3))],   # STM32
        "base-board": [((148.5, 1.52, 100.4), (0.0, 28.0, -41.1)),     # USB-C
                       ((148.5, 1.41, 109.7), (0.0, 18.8, -41.2))],    # FFC connector
    }
    for board, parts in centres.items():
        m = render.BOARD_GLB[board][1] @ render.IMPORTED
        for (x, y, z), want in parts:
            assert at(m, (x / 1000, -z / 1000, y / 1000)) == pytest.approx(want, abs=0.2)
    for board, (_, m) in render.BOARD_GLB.items():
        assert np.linalg.det(m[:3, :3]) == pytest.approx(1), board      # turned, not mirrored


@pytest.mark.skipif(not EXPORT.exists(), reason="the CAD export is not in Git")
def test_the_cad_export_has_every_part():
    parts = render.read_parts(EXPORT, set(render.BODIES))
    lo = {k: v.reshape(-1, 3).min(0) for k, v in parts.items()}
    hi = {k: v.reshape(-1, 3).max(0) for k, v in parts.items()}
    # Left-side parts are on the left, and the shoulder's turn about its axis.
    f = np.stack([motion.A, motion.Y, motion.C])
    for name in ("shoulder-bearing", "gear-12t", "screw", "stop"):
        v = (parts[name].reshape(-1, 3) - motion.SHOULDER) @ f.T
        assert np.allclose((v.min(0) + v.max(0))[1:] / 2, 0, atol=0.05), name
    assert (lo["waist-bearing"] + hi["waist-bearing"])[:2] / 2 == pytest.approx(motion.WAIST[:2], abs=0.05)
    assert hi["head-front"][2] - lo["base-bottom"][2] == pytest.approx(112.7, abs=0.5)     # its height


def surface(tris, count, seed=0):
    """Points spread evenly over the triangles."""
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
    rng = np.random.default_rng(seed)
    i = rng.choice(len(tris), count, p=area / area.sum())
    u, v = rng.random((2, count, 1))
    out = u + v > 1
    u, v = np.where(out, 1 - u, u), np.where(out, 1 - v, v)
    return a[i] + u * (b - a)[i] + v * (c - a)[i]


def clearance(arm, head):
    """Smallest distance from the arm's points to the head's, up to 4 mm; negative when the
    arm is in it."""
    middle, worst = head.mean(0), 4.0
    arm = arm[np.all((arm > head.min(0) - worst) & (arm < head.max(0) + worst), axis=1)]
    for some in np.array_split(arm, len(arm) // 100 + 1):
        if not len(some):
            continue
        d2 = ((some[:, None] - head[None]) ** 2).sum(2)
        near = d2.argmin(1)
        d = np.sqrt(d2[np.arange(len(some)), near])
        inside = np.linalg.norm(some - middle, axis=1) < np.linalg.norm(head[near] - middle, axis=1) - 0.3
        worst = min(worst, np.where(inside, -d, d).min())
    return worst


@pytest.mark.skipif(not EXPORT.exists(), reason="the CAD export is not in Git")
def test_a_raised_arm_reaches_the_head_unless_it_is_opened():
    parts = render.read_parts(EXPORT, {"arm-inner", "arm-outer", "head-front", "head-rear"})
    arm = surface(np.concatenate([parts["arm-inner"], parts["arm-outer"]]).astype(float), 3000)
    head = surface(np.concatenate([parts["head-front"], parts["head-rear"]]).astype(float), 25000)

    def gap(**angles):
        m = motion.links(REST._replace(**angles))
        return clearance(np.c_[arm, np.ones(len(arm))] @ m["left_arm"].T[:, :3],
                         np.c_[head, np.ones(len(head))] @ m["head"].T[:, :3])

    assert gap(left_pitch=180) < -1
    assert gap(left_pitch=motion.RAISED_PITCH) > 1
    for pitch in (150, 180):
        for tilt in (-15, 0, 15):
            assert gap(left_pitch=pitch, left_roll=motion.RAISED_MIN_ROLL, head=tilt) > 1.5


def test_read_stl_reads_both_kinds():
    tri = [((0, 0, 0), (1, 0, 0), (0, 1, 2))]
    ascii_ = b"solid x\nfacet normal 0 0 0\nouter loop\n" + b"".join(
        b"vertex %d %d %d\n" % p for p in tri[0]) + b"endloop\nendfacet\nendsolid x\n"
    binary = b"solid binary".ljust(80) + struct.pack("<I", 1) + struct.pack("<12fH", 0, 0, 0, *sum(tri[0], ()), 0)
    for data in (ascii_, binary):
        assert render.read_stl(data).tolist() == [[list(p) for p in tri[0]]]


def test_the_gif_keeps_a_pixel_until_it_visibly_changes():
    frames = np.zeros((4, 1, 2, 3), np.uint8)
    frames[:, 0, 0] = [[100] * 3, [103] * 3, [106] * 3, [107] * 3]     # drifts
    frames[:, 0, 1] = [[10] * 3, [10] * 3, [90, 10, 10], [90, 10, 10]]  # jumps, in one channel
    held = np.array(list(render.hold_still(iter(frames), 4)))
    assert held[:, 0, 0, 0].tolist() == [100, 100, 106, 106]
    assert held[:, 0, 1].tolist() == frames[:, 0, 1].tolist()

    # A shadow that fades leaves the plain background, not its last faint trace.
    plain = np.array(render.BACKGROUND)
    shadow = np.stack([plain - 40, plain - 8, plain - 3, plain]).astype(np.uint8).reshape(4, 1, 1, 3)
    held = np.array(list(render.hold_still(iter(shadow), 4)))
    assert held[2:, 0, 0].tolist() == [list(render.BACKGROUND)] * 2


# -------------------------------------------------------------- what it says


def test_the_captions_follow_each_other():
    for (_, end, *_), (start, *_) in zip(motion.CAPTIONS, motion.CAPTIONS[1:]):
        assert end <= start
    assert motion.CAPTIONS[-1][1] <= motion.duration()
    title, below, opacity = motion.caption(motion.INTRO + 1.0)
    assert (title, opacity) == ("Base", 1.0) and "USB-C" in below


def test_the_motion_captions_give_the_firmwares_ranges():
    said = " ".join(c[3] for c in motion.CAPTIONS)
    for joint, rng in motion.LIMITS.items():
        j = list(motion.LIMITS).index(joint) + 1
        assert re.search(rf"\bj{j}\b", said), joint
        assert f"{rng[0]:.0f}° to {rng[1]:.0f}°" in said, joint


def test_the_display_is_off_until_the_robot_is_on():
    lit = motion.INTRO + motion.POWER_ON
    assert motion.face(lit - 0.1) is None
    on = motion.face(lit + 0.6)
    assert on["openness"] == 1 and on["mood"] == "neutral"
    # The eyes look where the body turns: to the robot's right for a positive angle, which
    # is the display's left.
    turning = next(t for t in TIMES if motion.pose(t).body > 10)
    assert motion.face(turning)["gaze"][0] < 0
