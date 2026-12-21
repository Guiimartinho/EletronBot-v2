"""Controllers: where the face is -> joint angles.

YawController: horizontal error -> body yaw (joint j6). Velocity-style
(incremental) control: the waist turns at a rate proportional to the
horizontal error until the face is centered. Robust without an exact
pixel-to-degree mapping.

PitchController: vertical position -> head pitch (joint j1), an attention
cue. The camera is in the torso, so tilting the head does not move the
image: the head just tilts smoothly towards the face, and nods when
someone arrives.

Presence: whether someone is in view, and when they arrived; the arrival
starts the nod and the eyes' smile.
"""
import math


def _clamp(v, lim):
    return max(-lim, min(lim, v))


class YawController:
    def __init__(self, cfg):
        self.cfg = cfg
        self.yaw = 0.0        # current yaw command (deg)
        self.err_ema = 0.0    # smoothed error

    def update(self, face_cx, frame_w: int) -> float:
        if face_cx is None:
            # No face: drift slowly back to center, do not stick in a corner.
            self.yaw += (0.0 - self.yaw) * self.cfg.recenter_gain
            return self._clamp(self.yaw)

        err = (face_cx - frame_w / 2.0) / (frame_w / 2.0)   # normalized [-1, 1]
        if abs(err) < self.cfg.deadzone:
            err = 0.0
        self.err_ema = self.cfg.ema * err + (1.0 - self.cfg.ema) * self.err_ema

        step = self.cfg.kp * self.err_ema * self.cfg.yaw_sign   # deg per tick
        step = max(-self.cfg.max_rate, min(self.cfg.max_rate, step))  # rate limit
        self.yaw = self._clamp(self.yaw + step)
        return self.yaw

    def _clamp(self, v: float) -> float:
        lim = self.cfg.yaw_limit
        return max(-lim, min(lim, v))


class PitchController:
    def __init__(self, cfg):
        self.cfg = cfg
        self.base = 0.0     # where the head points, without the nod (deg)
        self.pitch = 0.0    # the command: base + nod (deg)
        self._nod = None    # ticks into the current nod, or None

    def update(self, face_cy, frame_h: int, arrived: bool = False) -> float:
        cfg = self.cfg
        if face_cy is None:
            target = 0.0
        else:
            err = (frame_h / 2.0 - face_cy) / (frame_h / 2.0)   # +1 = top edge
            target = cfg.pitch_sign * cfg.pitch_gain * max(-1.0, min(1.0, err))
        target = _clamp(target, cfg.pitch_limit)
        self.base += _clamp(cfg.pitch_ema * (target - self.base), cfg.pitch_max_rate)

        if arrived and cfg.nod_depth > 0 and cfg.nod_ticks > 0:
            self._nod = 0
        nod = 0.0
        if self._nod is not None:
            # One dip and back up: half a sine wave, downwards.
            self._nod += 1
            if self._nod >= cfg.nod_ticks:
                self._nod = None
            else:
                nod = -cfg.pitch_sign * cfg.nod_depth * math.sin(math.pi * self._nod / cfg.nod_ticks)
        self.pitch = _clamp(self.base + nod, cfg.pitch_limit)
        return self.pitch


class Presence:
    """Someone in view or not, with the arrivals.

    A face seen again within `reacquire_s` of the last one is the same
    visit (detectors and trackers drop a face now and then); after longer
    than that it is someone arriving.
    """

    def __init__(self, reacquire_s: float = 1.0):
        self.reacquire_s = reacquire_s
        self.present = False
        self.arrived = False      # true on the update someone arrives
        self.arrived_at = None    # time of the last arrival
        self.last_seen = None     # time a face was last seen
        self.started = None       # time of the first update

    def update(self, seen: bool, t: float) -> None:
        if self.started is None:
            self.started = t
        self.arrived = False
        if seen:
            away = math.inf if self.last_seen is None else t - self.last_seen
            if not self.present and away >= self.reacquire_s:
                self.arrived = True
                self.arrived_at = t
            self.present = True
            self.last_seen = t
        else:
            self.present = False

    def absent_for(self, t: float) -> float:
        """Seconds without a face in view (0 while someone is there)."""
        if self.present:
            return 0.0
        since = self.last_seen if self.last_seen is not None else self.started
        return 0.0 if since is None else t - since
