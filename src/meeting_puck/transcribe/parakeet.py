"""Parakeet TDT 0.6B v3 (int8) through sherpa-onnx. CPU, or CoreML to try. Fully offline."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from meeting_puck.models import PARAKEET, require


def _one(folder: Path, pattern: str) -> str:
    matches = sorted(folder.glob(pattern))
    if not matches:
        raise FileNotFoundError(f"No {pattern} in {folder}")
    return str(matches[0])


class Parakeet:
    def __init__(self, threads: int, provider: str = "cpu"):
        import sherpa_onnx

        folder = require(PARAKEET)
        self.name = f"parakeet-tdt-0.6b-v3-int8 (onnx {provider}, {threads} threads)"
        self._rec = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=_one(folder, "encoder*.onnx"),
            decoder=_one(folder, "decoder*.onnx"),
            joiner=_one(folder, "joiner*.onnx"),
            tokens=_one(folder, "tokens.txt"),
            model_type="nemo_transducer",
            num_threads=threads,
            provider=provider,
        )

    def transcribe(self, samples: np.ndarray, sample_rate: int) -> str:
        stream = self._rec.create_stream()
        stream.accept_waveform(sample_rate, np.ascontiguousarray(samples, np.float32))
        self._rec.decode_stream(stream)
        return stream.result.text.strip()
