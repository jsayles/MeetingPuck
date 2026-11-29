"""Parakeet TDT 0.6B v3 (int8) through sherpa-onnx. CPU, fully offline."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from meeting_puck.models import PARAKEET, require


def _one(folder: Path, pattern: str) -> str:
    matches = sorted(folder.glob(pattern))
    if not matches:
        raise FileNotFoundError(f"No {pattern} in {folder}")
    return str(matches[0])


class Parakeet:
    name = "parakeet-tdt-0.6b-v3-int8"

    def __init__(self, num_threads: int | None = None):
        import sherpa_onnx

        folder = require(PARAKEET)
        self._rec = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=_one(folder, "encoder*.onnx"),
            decoder=_one(folder, "decoder*.onnx"),
            joiner=_one(folder, "joiner*.onnx"),
            tokens=_one(folder, "tokens.txt"),
            model_type="nemo_transducer",
            num_threads=num_threads or min(4, os.cpu_count() or 1),
        )

    def transcribe(self, samples: np.ndarray, sample_rate: int) -> str:
        stream = self._rec.create_stream()
        stream.accept_waveform(sample_rate, np.ascontiguousarray(samples, np.float32))
        self._rec.decode_stream(stream)
        return stream.result.text.strip()
