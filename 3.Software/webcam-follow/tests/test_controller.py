"""Unit tests for the controllers (pure logic, no hardware).

Run from the webcam-follow folder:
    python -m pytest tests/ -v
"""
import pytest

from config import Config
from controller import PitchController, Presence, YawController

WIDTH = 640


def fresh():
    return YawController(Config())


def test_starts_centered():
    assert fresh().yaw == 0.0


def test_centered_face_keeps_yaw_near_zero():
    ctl = fresh()
    for _ in range(20):
        ctl.update(WIDTH / 2, WIDTH)   # face dead-center -> deadzone
    assert abs(ctl.yaw) < 1e-6


def test_face_right_moves_yaw_consistently():
    ctl = fresh()
    first = ctl.update(WIDTH * 0.9, WIDTH)   # face to the right
    second = ctl.update(WIDTH * 0.9, WIDTH)
    # yaw should move and keep moving the same direction while error persists
    assert first != 0.0
    assert abs(second) > abs(first)
    assert (first > 0) == (second > 0)


def test_sign_inverts_direction():
    cfg_pos = Config(); cfg_pos.yaw_sign = +1
    cfg_neg = Config(); cfg_neg.yaw_sign = -1
    a = YawController(cfg_pos).update(WIDTH * 0.9, WIDTH)
    b = YawController(cfg_neg).update(WIDTH * 0.9, WIDTH)
    assert (a > 0) != (b > 0)


def test_rate_limit_respected():
    cfg = Config()
    ctl = YawController(cfg)
    prev = ctl.yaw
    ctl.update(WIDTH, WIDTH)   # maximum error
    assert abs(ctl.yaw - prev) <= cfg.max_rate + 1e-9


def test_yaw_is_clamped_to_limit():
    cfg = Config()
    ctl = YawController(cfg)
    for _ in range(1000):       # push hard to one side for a long time
        ctl.update(WIDTH, WIDTH)
    assert ctl.yaw <= cfg.yaw_limit + 1e-9
    assert ctl.yaw >= -cfg.yaw_limit - 1e-9
    assert abs(ctl.yaw - cfg.yaw_limit) < 1e-3   # should saturate near the limit


def test_deadzone_ignores_small_error():
    cfg = Config()
    ctl = YawController(cfg)
    # error just inside the deadzone -> no movement
    cx = WIDTH / 2 + (cfg.deadzone * 0.5) * (WIDTH / 2)
    ctl.update(cx, WIDTH)
    assert abs(ctl.yaw) < 1e-6


def test_no_face_recenters_toward_zero():
    cfg = Config()
    ctl = YawController(cfg)
    ctl.yaw = 50.0
    ctl.update(None, WIDTH)
    assert 0.0 <= ctl.yaw < 50.0   # drifted toward center, not past it


def test_no_face_from_zero_stays_zero():
    ctl = fresh()
    ctl.update(None, WIDTH)
    assert ctl.yaw == 0.0


# --- head pitch (attention) ---

HEIGHT = 480


def run_pitch(ctl, cy, ticks):
    for _ in range(ticks):
        ctl.update(cy, HEIGHT)
    return ctl.pitch


def test_head_tilts_towards_a_face_above_or_below():
    assert run_pitch(PitchController(Config()), HEIGHT * 0.1, 200) == pytest.approx(8.0, abs=0.1)
    assert run_pitch(PitchController(Config()), HEIGHT * 0.9, 200) == pytest.approx(-8.0, abs=0.1)


def test_pitch_sign_inverts_the_tilt():
    cfg = Config()
    cfg.pitch_sign = -1
    assert run_pitch(PitchController(cfg), HEIGHT * 0.1, 200) < -7.0


def test_pitch_is_rate_limited_and_clamped():
    cfg = Config()
    cfg.pitch_gain = 100.0
    ctl = PitchController(cfg)
    assert abs(ctl.update(0, HEIGHT)) == pytest.approx(cfg.pitch_max_rate)
    assert run_pitch(ctl, 0, 500) == pytest.approx(cfg.pitch_limit)


def test_head_levels_out_without_a_face():
    ctl = PitchController(Config())
    run_pitch(ctl, HEIGHT * 0.1, 200)
    assert abs(run_pitch(ctl, None, 300)) < 0.1


def test_nod_when_someone_arrives():
    cfg = Config()
    ctl = PitchController(cfg)
    track = [ctl.update(HEIGHT / 2, HEIGHT, arrived=(i == 0)) for i in range(cfg.nod_ticks + 5)]
    assert min(track) == pytest.approx(-cfg.nod_depth)       # down first (pitch_sign +1)
    assert track.index(min(track)) == cfg.nod_ticks // 2 - 1
    assert track[cfg.nod_ticks - 1:] == [0.0] * 6             # and back level


def test_no_nod_when_disabled():
    cfg = Config()
    cfg.nod_depth = 0.0
    ctl = PitchController(cfg)
    assert all(ctl.update(HEIGHT / 2, HEIGHT, arrived=(i == 0)) == 0.0 for i in range(20))


# --- presence ---

def test_arrivals_ignore_short_dropouts():
    p = Presence(reacquire_s=1.0)
    p.update(True, 0.0)
    assert p.arrived and p.present and p.arrived_at == 0.0
    p.update(True, 0.1)
    assert not p.arrived
    p.update(False, 0.2)
    assert not p.present and p.absent_for(0.5) == pytest.approx(0.4)
    p.update(True, 0.5)
    assert not p.arrived                    # back within a second: the same visit
    p.update(False, 0.6)
    p.update(True, 2.0)
    assert p.arrived and p.arrived_at == 2.0
    assert p.absent_for(2.0) == 0.0


def test_absent_for_counts_from_the_start_when_nobody_came():
    p = Presence()
    assert p.absent_for(1.0) == 0.0
    p.update(False, 3.0)
    assert p.absent_for(5.0) == pytest.approx(2.0)
