"""Parakeet TDT 0.6B v3 through MLX (parakeet-mlx), on the Apple GPU. Fully offline.

Audio goes in as a numpy array; parakeet-mlx's own file loader (ffmpeg) is not used.

MLX streams belong to the thread that created them: a model loaded on one
thread and run on another fails with "There is no Stream(cpu, 1) in current
thread" (seen 2026-11-30, mlx 0.32.5, only once real speech is decoded). So the
load, the warm-up and every transcription run on one thread owned by this class.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np

from meeting_puck.models import PARAKEET_MLX, require


class ParakeetMLX:
    name = "parakeet-tdt-0.6b-v3 (mlx bf16)"

    def __init__(self):
        self._thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mlx")
        self._thread.submit(self._load).result()

    def _load(self) -> None:
        import mlx.core as mx
        from parakeet_mlx import from_pretrained

        self._model = from_pretrained(str(require(PARAKEET_MLX)), dtype=mx.bfloat16)
        sr = self._model.preprocessor_config.sample_rate
        self._transcribe(np.zeros(sr, np.float32), sr)  # warm-up: compile the kernels now

    def transcribe(self, samples: np.ndarray, sample_rate: int) -> str:
        return self._thread.submit(self._transcribe, samples, sample_rate).result()

    def _transcribe(self, samples: np.ndarray, sample_rate: int) -> str:
        import mlx.core as mx
        from parakeet_mlx.audio import get_logmel

        cfg = self._model.preprocessor_config
        if sample_rate != cfg.sample_rate:
            raise ValueError(f"MLX Parakeet needs {cfg.sample_rate} Hz audio, got {sample_rate}")
        # float32 in, as parakeet-mlx's own loader does: get_logmel reads the
        # complex STFT back as the input dtype, so bf16 audio breaks the shapes.
        mel = get_logmel(mx.array(np.ascontiguousarray(samples, np.float32)), cfg)
        return self._model.generate(mel)[0].text.strip()
