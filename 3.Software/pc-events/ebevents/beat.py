"""The beat of the music that the computer plays: whether there is music, how fast it is, and
when the next beat falls.

Each beat of most music starts something: a drum, a bass, a chord. So the sound is cut in
slices of 23 ms, and what grows from one to the next, in each band of pitches, says how much
starts there. The beat is what comes back at even times in the last seconds of that.
"""

from __future__ import annotations

import numpy as np

RATE = 22050
HOP = 512                       # samples between slices: 23 ms
WINDOW = 1024
SECONDS = 6.0                   # how much of the past it looks at
SLOWEST, FASTEST = 62, 190      # beats a minute
TOO_FAST = 152                  # faster than this, the robot moves every other beat
QUIET = 0.0003                  # loudness below which there is no music


class Beat:
    def __init__(self):
        n = round(SECONDS * RATE / HOP)
        self.starts = np.zeros((2, n))                  # how much starts in each slice, the newest last:
                                                        # in all the bands, and in the low ones
        self.loud = np.zeros(n)
        self.past = np.zeros(WINDOW, np.float32)
        self.left = np.zeros(0, np.float32)
        self.window = np.hanning(WINDOW).astype(np.float32)
        edges = np.geomspace(35, 9000, 17)              # sixteen bands, as the ear has them
        bins = np.fft.rfftfreq(WINDOW, 1 / RATE)
        self.bands = np.stack([((bins >= a) & (bins < b)) / max(1, ((bins >= a) & (bins < b)).sum())
                               for a, b in zip(edges, edges[1:])]).astype(np.float32)
        self.before: np.ndarray | None = None
        self.slices = 0                                 # since the start: the clock, in HOPs
        self.playing = False
        self.score = 0.0                                # how alike the last seconds are to themselves, later
        self.sure = 0.0                                 # seconds that it has sounded like music, or not
        self.period = 0.0                               # slices from one beat to the next; 0: not known
        self.seen = 0.0                                 # the period found the last time
        self.next_beat = 0.0                            # in slices

    @property
    def tempo(self) -> float:
        return 60 * RATE / HOP / self.period if self.period else 0.0

    @property
    def now(self) -> float:
        """Seconds of sound heard."""
        return self.slices * HOP / RATE

    def feed(self, sound: np.ndarray) -> list[float]:
        """Take more sound (mono, at RATE). Returns the beats it is time to get ready for: when
        each falls, in seconds of sound, at most a slice more than 0.12 s ahead."""
        sound = np.concatenate([self.left, sound.astype(np.float32)])
        beats = []
        for i in range(0, len(sound) - HOP + 1, HOP):
            self._slice(sound[i:i + HOP])
            if self.playing and self.period and self.next_beat - self.slices <= 0.12 * RATE / HOP:
                beats.append(self.next_beat * HOP / RATE)
                self.next_beat += self.period
        self.left = sound[len(sound) // HOP * HOP:]
        return beats

    def _slice(self, new: np.ndarray) -> None:
        self.past = np.concatenate([self.past[HOP:], new])
        self.loud = np.roll(self.loud, -1)
        self.loud[-1] = float(np.sqrt(np.mean(new ** 2)))
        spectrum = np.abs(np.fft.rfft(self.past * self.window)) / max(float(self.loud.max()), QUIET)
        level = np.log1p(3 * (self.bands @ spectrum))
        more = np.zeros_like(level) if self.before is None else np.maximum(level - self.before, 0)
        self.before = level
        self.starts = np.roll(self.starts, -1, axis=1)
        self.starts[:, -1] = more.mean(), more[:5].mean()
        self.slices += 1
        if self.slices % 11 == 0:                       # four times a second
            self._listen(11 * HOP / RATE)

    def _listen(self, seconds: float) -> None:
        """Look at the last seconds again: is it music, and where are the beats?"""
        heard = min(self.slices, self.starts.shape[1])
        found = None
        if heard > 3.0 * RATE / HOP and np.median(self.loud[-heard:]) > QUIET:
            found = self._find(self.starts[:, -heard:])
        # Music keeps its time: speech and noise seem to have another one at every look.
        same = found is not None and abs(found[0] / self.seen - 1) < 0.04 if self.seen else False
        self.seen = found[0] if found else 0.0
        self.sure = min(self.sure + seconds, 1.0) if same else max(self.sure - seconds, -1.2)
        if self.loud[-round(0.9 * RATE / HOP):].max() < QUIET:           # silence: it is over
            self.playing, self.period, self.sure = False, 0.0, min(self.sure, 0.0)
        elif self.sure >= 0.75:
            self.playing = True
        elif self.sure <= -1.0:
            self.playing, self.period = False, 0.0
        if found and self.playing:
            self._follow(*found)

    def _find(self, starts: np.ndarray) -> tuple[float, float] | None:
        """(slices between beats, slices since the last beat), if something comes back at even
        times."""
        curves, alike = [], []
        n = starts.shape[1]
        for x in starts:
            x = np.maximum(x - np.convolve(np.pad(x, 8, mode="edge"), np.ones(17) / 17, "valid"), 0)     # what stands out
            if x.max() <= 1e-6:
                continue
            x = np.convolve(np.minimum(x / (x.std() + 1e-9), 4.0), [0.25, 0.5, 0.25], "same")
            y = x - x.mean()
            spectrum = np.fft.rfft(y, 2 * n)
            same = np.fft.irfft(spectrum * np.conj(spectrum))[:n] / (np.arange(n, 0, -1) + 1e-9)         # with itself, later
            curves.append(x)
            alike.append(same / (same[0] + 1e-9))
        if not curves:
            return None
        x, same = np.mean(curves, axis=0), np.mean(alike, axis=0)
        per_minute = 60 * RATE / HOP
        lags = np.arange(int(per_minute / FASTEST), int(per_minute / SLOWEST) + 1)

        def at(lag):                                    # between slices
            return np.interp(lag, np.arange(n), same)

        # A beat comes back after one, two and four; and people tap at about 120 a minute.
        score = (at(lags) + 0.8 * at(2 * lags) + 0.6 * at(np.minimum(4 * lags, n - 1))) / 2.4
        likely = np.exp(-0.5 * (np.log2(per_minute / lags / 118) / 0.75) ** 2)
        best = int(np.argmax(score * likely))
        self.score = float(score[best])
        if self.score < 0.2:
            return None
        # Finer, by how well longer runs of beats agree.
        fine = np.linspace(lags[best] - 1, lags[best] + 1, 81)
        runs = [k for k in (1, 2, 3, 4, 6, 8) if k * fine[-1] < n - 2]
        period = float(fine[np.argmax(sum(at(k * fine) for k in runs))])
        if per_minute / period > TOO_FAST:
            period *= 2
        # Where the beats fall: the offset whose slices start the most.
        offsets = np.arange(0, period, 0.5)
        past = np.arange(int((n - 1) / period))
        power = [np.interp(n - 1 - o - past * period, np.arange(n), x).mean() for o in offsets]
        return period, float(offsets[int(np.argmax(power))])

    def _follow(self, period: float, since: float) -> None:
        """Go on from the beats found, without a jump when they agree with those expected."""
        beat = self.slices - 1 - since
        if self.period and abs(period / self.period - 1) < 0.06:
            self.period += 0.25 * (period - self.period)
            off = (beat - self.next_beat + self.period / 2) % self.period - self.period / 2
            if abs(off) < 0.25 * self.period:
                self.next_beat += 0.3 * off
                return
        self.period = period
        self.next_beat = beat + period * np.ceil((self.slices - beat) / period + 1e-6)
