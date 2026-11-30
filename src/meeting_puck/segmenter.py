"""Cut the audio stream into speech segments with Silero VAD (via sherpa-onnx).

The chip does the audio processing and direction finding. Silero only decides
where speech starts and stops: a guided test on 2026-11-29 showed the chip's speech
signals fire on typing, tapping and paper (81 to 91%), Silero on none of it.

Audio reaches the VAD after a short delay. When the mute button is pressed,
the delayed audio is zeroed so the press "thump" never reaches a segment.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np

DELAY_S = 0.5


@dataclass
class Segment:
    start: float  # seconds since session start
    end: float
    samples: np.ndarray  # float32 mono


class Segmenter:
    def __init__(self, vad, window: int, sample_rate: int, delay_s: float = DELAY_S):
        self.vad = vad
        self.window = window
        self.sr = sample_rate
        self.delay = int(delay_s * sample_rate)
        self._pending: deque[np.ndarray] = deque()  # delayed audio, oldest first
        self._pending_len = 0
        self._carry = np.zeros(0, np.float32)  # partial window for the VAD
        self._released = 0  # samples handed to the VAD so far

    @property
    def processed(self) -> float:
        """Seconds of audio the VAD has seen (lags the input by the delay)."""
        return self._released / self.sr

    @classmethod
    def silero(cls, model_path: Path, sample_rate: int, max_segment_s: float = 20.0) -> Segmenter:
        import sherpa_onnx

        cfg = sherpa_onnx.VadModelConfig()
        cfg.silero_vad.model = str(model_path)
        cfg.silero_vad.threshold = 0.5
        cfg.silero_vad.min_silence_duration = 0.5
        cfg.silero_vad.min_speech_duration = 0.25
        cfg.silero_vad.max_speech_duration = max_segment_s
        cfg.sample_rate = sample_rate
        vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=max_segment_s + 30)
        return cls(vad, cfg.silero_vad.window_size, sample_rate)

    def feed(self, samples: np.ndarray) -> list[Segment]:
        """Add new audio. Returns any segments that finished."""
        self._pending.append(np.asarray(samples, np.float32))
        self._pending_len += len(samples)
        released = []
        while self._pending_len - len(self._pending[0]) >= self.delay:
            block = self._pending.popleft()
            self._pending_len -= len(block)
            released.append(block)
        if not released:
            return []
        return self._to_vad(np.concatenate(released))

    def discard_recent(self) -> None:
        """Zero the delayed audio (the last DELAY_S seconds), e.g. a button thump."""
        self._pending = deque(np.zeros_like(b) for b in self._pending)

    def flush(self) -> list[Segment]:
        """End of session: push everything through and close any open segment."""
        out = []
        if self._pending:
            out += self._to_vad(np.concatenate(list(self._pending)))
            self._pending.clear()
            self._pending_len = 0
        if len(self._carry):
            pad = np.zeros(self.window - len(self._carry), np.float32)
            self.vad.accept_waveform(np.concatenate([self._carry, pad]))
            self._carry = np.zeros(0, np.float32)
        self.vad.flush()
        return out + self._pop()

    def _to_vad(self, samples: np.ndarray) -> list[Segment]:
        self._released += len(samples)
        buf = np.concatenate([self._carry, samples])
        n = len(buf) // self.window * self.window
        for i in range(0, n, self.window):
            self.vad.accept_waveform(buf[i : i + self.window])
        self._carry = buf[n:]
        return self._pop()

    def _pop(self) -> list[Segment]:
        out = []
        while not self.vad.empty():
            seg = self.vad.front
            samples = np.array(seg.samples, np.float32)
            start = seg.start / self.sr
            out.append(Segment(start, start + len(samples) / self.sr, samples))
            self.vad.pop()
        return out
