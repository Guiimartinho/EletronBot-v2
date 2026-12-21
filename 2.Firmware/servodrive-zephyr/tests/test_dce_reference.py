"""Reference for the ServoDrive control law, in Python.

The original firmware's DCE (legacy/2.Firmware/ServoDrive-fw-ll/src/motor.cpp)
and its 200 Hz loop (main1.cpp), run against the emulated joint that the
firmware's native_sim test uses (tests/control/src/plant.c): a motor of up to
600 deg/s at full PWM with a 30 ms time constant, read by a potentiometer of
250..3000 counts over 0..180 degrees. It shows that the original's default
gains settle such a joint without overshoot; the C test checks the same with
the firmware's own code.

Run: python -m pytest 2.Firmware/servodrive-zephyr/tests -q
"""
import pytest

CONTROL_HZ = 200
DEFAULTS = dict(kp=10.0, ki=0.0, kv=0.0, kd=50.0, torque=0.5)


class Dce:
    """Motor::CalcDceOutput and Motor::SetTorqueLimit."""

    INTEGRAL_LIMIT = 500.0

    def __init__(self, kp, ki, kv, kd, torque):
        self.kp, self.ki, self.kv, self.kd = kp, ki, kv, kd
        self.limit = min(max(torque, 0.0), 1.0) * 1000.0
        self.set_point_pos = self.set_point_vel = 0.0
        self.integral_pos = self.integral_vel = self.last_error = 0.0

    def _clamp(self, v, limit):
        return max(-limit, min(limit, v))

    def calc(self, input_pos, input_vel=0.0):
        error_pos = input_pos - self.set_point_pos
        error_vel = input_vel - self.set_point_vel
        delta_pos = error_pos - self.last_error
        self.last_error = error_pos
        self.integral_pos = self._clamp(self.integral_pos + error_pos, self.INTEGRAL_LIMIT)
        self.integral_vel = self._clamp(self.integral_vel + error_vel, self.INTEGRAL_LIMIT)
        out = (self.kp * error_pos + self.ki * self.integral_pos
               + self.kv * self.integral_vel + self.kd * delta_pos)
        return self._clamp(out, self.limit)


def set_pwm(pwm):
    """Motor::SetPwm: (channel 1, channel 2) duty, 0..1000."""
    if pwm >= 0:
        return 0, min(pwm, 1000)
    return min(-pwm, 1000), 0


def run(target, start=45.0, seconds=2.0, **gains):
    """The joint under the original loop; returns (angles, duties) per period."""
    dce = Dce(**{**DEFAULTS, **gains})
    dce.set_point_pos = target
    angle, speed = start, 0.0
    angles, duties = [], []
    for _ in range(int(seconds * CONTROL_HZ)):
        raw = round(250 + angle / 180 * 2750)
        measured = 180 * (raw - 250) / 2750
        ch1, ch2 = set_pwm(int(dce.calc(measured, 0.0)))  # (int16_t) truncates
        drive = (ch1 - ch2) / 1000
        for _ in range(10):  # 0.5 ms steps, as plant.c
            speed += (600 * drive - speed) / 0.030 * 0.0005
            angle += speed * 0.0005
        angles.append(angle)
        duties.append((ch1, ch2))
    return angles, duties


@pytest.mark.parametrize("target", [120.0, 30.0, 90.0])
def test_default_gains_settle_without_overshoot(target):
    angles, _ = run(target)
    assert abs(angles[-1] - target) < 1.0
    overshoot = (max(angles) - target) if target > 45 else (target - min(angles))
    assert overshoot < 1.0


def test_channel_1_raises_the_angle_channel_2_lowers_it():
    _, up = run(120.0, seconds=0.1)
    _, down = run(10.0, seconds=0.1)
    assert all(ch2 == 0 for _, ch2 in up) and any(ch1 > 0 for ch1, _ in up)
    assert all(ch1 == 0 for ch1, _ in down) and any(ch2 > 0 for _, ch2 in down)


def test_output_is_clamped_to_the_torque_limit():
    _, duties = run(170.0, start=0.0, seconds=0.5, torque=0.2)
    assert max(max(d) for d in duties) == 200
    dce = Dce(**{**DEFAULTS, "torque": 3.0})
    assert dce.limit == 1000.0


def test_error_sum_stops_at_500():
    dce = Dce(kp=0, ki=1.0, kv=0, kd=0, torque=1.0)
    for _ in range(10):
        out = dce.calc(100.0)
    assert dce.integral_pos == 500.0 and out == 500.0


def test_zero_error_gives_zero_output_at_rest():
    dce = Dce(**DEFAULTS)
    dce.set_point_pos = 30.0
    dce.last_error = 0.0
    assert dce.calc(30.0) == 0.0
