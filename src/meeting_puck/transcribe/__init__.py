"""Speech-to-text backends. All run locally.

A backend takes mono float32 audio and returns text. Parakeet (sherpa-onnx) is
the default. Whisper, a localhost endpoint (Llama.app) or SCN can be added later
behind the same interface.
"""

from __future__ import annotations

from typing import Protocol

import numpy as np


class Transcriber(Protocol):
    name: str

    def transcribe(self, samples: np.ndarray, sample_rate: int) -> str: ...
