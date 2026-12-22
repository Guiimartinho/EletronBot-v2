"""Speaking: Piper's voices, a little higher, as a small robot's; and playing them."""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np

PITCH = 1.16            # how much higher than the recorded voice
STEP = 1 / 30           # seconds between two looks at how loud it is


class Voice:
    def __init__(self, model: Path, pitch: float = PITCH, steady: bool = False):
        """`steady`: a text always sounds the same, for the tests; people do not speak so."""
        from piper_tts import PiperVoice, SynthesisConfig
        self.piper = PiperVoice.load(str(model))
        # Spoken slower and played faster: higher, at the same speed.
        self.settings = SynthesisConfig(length_scale=pitch, **({"noise_scale": 0.0, "noise_w_scale": 0.0} if steady else {}))
        self.rate = round(self.piper.config.sample_rate * pitch)

    def __call__(self, text: str) -> np.ndarray:
        """The sound of a text, at self.rate."""
        parts = [c.audio_float_array for c in self.piper.synthesize(text, self.settings)]
        return np.concatenate(parts).astype(np.float32) if parts else np.zeros(0, np.float32)


def loudness(sound: np.ndarray, rate: int, step: float = STEP) -> np.ndarray:
    """How loud it is, 0 to 1, for each `step` seconds."""
    n = max(1, round(rate * step))
    padded = np.pad(sound, (0, -len(sound) % n)).reshape(-1, n)
    level = np.sqrt((padded.astype(np.float64) ** 2).mean(axis=1))
    return np.clip(level / max(float(np.percentile(level, 95)) if len(level) else 0, 0.02), 0, 1)


class Speakers:
    """The computer's sound output."""

    def __init__(self, device: int | str | None = None):
        import sounddevice
        self.sounddevice, self.device = sounddevice, device

    def play(self, sound: np.ndarray, rate: int, each=None) -> None:
        """Play it, calling each(i) as the i-th step of loudness() is heard."""
        n = round(rate * STEP)
        with self.sounddevice.OutputStream(samplerate=rate, channels=1, dtype="float32", device=self.device) as out:
            for i in range(0, len(sound), n):
                if each is not None:
                    each(i // n)
                out.write(sound[i:i + n].reshape(-1, 1))
            out.write(np.zeros((round(0.08 * rate), 1), np.float32))        # or the last word is cut


class NoSound:
    """In place of the speakers: it takes as long, and nobody hears it."""

    def __init__(self, faster: float = 1.0):
        self.faster, self.played = faster, []

    def play(self, sound: np.ndarray, rate: int, each=None) -> None:
        self.played.append((sound, rate))
        for i in range(len(loudness(sound, rate))):
            if each is not None:
                each(i)
            time.sleep(STEP / self.faster)
