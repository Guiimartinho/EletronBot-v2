"""Listening: cutting what the microphone hears into what somebody says, and writing it down.

The sound stays in memory, only while somebody speaks, and is never saved.
"""

from __future__ import annotations

import queue
from collections import deque
from pathlib import Path

import numpy as np

from .words import VOCABULARY

RATE = 16000                # what Whisper hears
BLOCK = 512                 # samples in a block: 32 ms


class Segmenter:
    """From blocks of sound to whole sentences: from a little before somebody starts to speak
    until they have been quiet for a moment. What counts as quiet follows the room."""

    BEFORE, QUIET, LONGEST, SHORTEST = 0.5, 0.75, 12.0, 0.25        # seconds
    OPEN, CLOSE = 10.0, 6.0                                         # decibels over the room's noise

    def __init__(self):
        self.reset()
        self.floor: float | None = None                             # the room's noise; not known yet
        self.first: list[float] = []

    def reset(self) -> None:
        self.before: deque = deque(maxlen=round(self.BEFORE * RATE / BLOCK))
        self.speech: list[np.ndarray] = []
        self.levels: list[float] = []
        self.loud = self.quiet = 0

    @property
    def speaking(self) -> bool:
        return bool(self.speech)

    def feed(self, block: np.ndarray) -> np.ndarray | None:
        """A sentence, when this block ends one."""
        level = 20 * np.log10(float(np.sqrt(np.mean(np.square(block, dtype=np.float64)))) + 1e-6)
        if self.floor is None:                                      # the first half second tells
            self.first.append(level)
            if len(self.first) * BLOCK >= 0.5 * RATE:
                self.floor = max(float(np.percentile(self.first, 30)), -70.0)
            return None
        if not self.speech:
            self.before.append(block)
            # Down at once, up slowly: 3 dB a second.
            self.floor = min(level, self.floor + 0.1) if level > self.floor else 0.7 * self.floor + 0.3 * level
            self.floor = max(self.floor, -70.0)
            self.loud = self.loud + 1 if level > self.floor + self.OPEN else max(0, self.loud - 1)
            if self.loud >= 3:
                self.speech, self.quiet = list(self.before), 0
                self.before.clear()
            return None
        self.speech.append(block)
        self.levels.append(level)
        self.loud += level > self.floor + self.CLOSE
        self.quiet = 0 if level > self.floor + self.CLOSE else self.quiet + 1
        if self.quiet * BLOCK < self.QUIET * RATE and len(self.speech) * BLOCK < self.LONGEST * RATE:
            return None
        sound, loud = np.concatenate(self.speech), self.loud
        if self.quiet * BLOCK < self.QUIET * RATE:                  # it never got quiet: the room is louder now
            self.floor = max(self.floor, float(np.percentile(self.levels, 20)))
        self.reset()
        return sound if loud * BLOCK >= self.SHORTEST * RATE else None


class Ears:
    """Whisper, on the processor or on a graphics card."""

    def __init__(self, model: Path, language: str, gpu: bool = False, threads: int = 8):
        from faster_whisper import WhisperModel
        self.language = language
        self.whisper = WhisperModel(str(model), device="cuda" if gpu else "cpu", local_files_only=True,
                                    compute_type="int8_float16" if gpu else "int8", cpu_threads=threads)

    def __call__(self, sound: np.ndarray) -> str:
        """What was said; "" for a noise."""
        # A little silence around, and the same loudness: the first word is hard otherwise.
        sound = sound / max(float(np.abs(sound).max()), 0.02) * 0.6
        rest = np.zeros(RATE // 4, np.float32)
        segments, _ = self.whisper.transcribe(
            np.concatenate([rest, sound, rest]).astype(np.float32), language=self.language, beam_size=3,
            condition_on_previous_text=False, without_timestamps=True, vad_filter=True, hotwords=VOCABULARY[self.language])
        # On noise it makes sentences up, and is not sure of them.
        return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6 and s.avg_logprob > -1.3).strip()


class Microphone:
    """The computer's microphone, block by block."""

    def __init__(self, device: int | str | None = None):
        import sounddevice
        self.blocks: queue.Queue = queue.Queue(maxsize=400)
        self.stream = sounddevice.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=BLOCK, device=device,
                                              callback=self._heard)
        self.stream.start()

    def _heard(self, data, frames, when, status) -> None:
        try:
            self.blocks.put_nowait(data[:, 0].copy())
        except queue.Full:
            pass

    def read(self, timeout: float = 0.2) -> np.ndarray | None:
        try:
            return self.blocks.get(timeout=timeout)
        except queue.Empty:
            return None

    def forget(self) -> None:
        """Drop what it heard and nobody read: the robot's own voice."""
        while not self.blocks.empty():
            self.blocks.get_nowait()

    def close(self) -> None:
        self.stream.close()
