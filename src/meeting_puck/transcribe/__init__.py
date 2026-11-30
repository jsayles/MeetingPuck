"""Speech-to-text backends. All run locally.

A backend takes mono float32 audio and returns text. puck.toml picks one:
`mlx` (Parakeet on the Apple GPU, the default) or `onnx` (Parakeet int8
through sherpa-onnx, on the CPU or CoreML). Others can be added behind the
same interface.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

import numpy as np

if TYPE_CHECKING:
    from meeting_puck.config import Config


class Transcriber(Protocol):
    name: str

    def transcribe(self, samples: np.ndarray, sample_rate: int) -> str: ...


def make(cfg: Config) -> Transcriber:
    if cfg.backend == "mlx":
        from meeting_puck.transcribe.parakeet_mlx import ParakeetMLX

        return ParakeetMLX()
    from meeting_puck.transcribe.parakeet import Parakeet

    return Parakeet(threads=cfg.onnx_threads, provider=cfg.onnx_provider)
