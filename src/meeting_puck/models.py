"""Local model files. `puck setup` downloads them once; runtime only reads them.

All models come from sherpa-onnx GitHub releases (no account, no token).
They live in <project>/models/ unless PUCK_MODELS points elsewhere.
"""

from __future__ import annotations

import os
import shutil
import tarfile
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

_RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models"

MODELS_DIR = Path(os.environ.get("PUCK_MODELS", Path(__file__).resolve().parents[2] / "models"))


@dataclass(frozen=True)
class Model:
    name: str
    url: str
    path: Path  # file (single download) or folder (extracted archive)
    size_mb: int


SILERO_VAD = Model(
    name="Silero VAD",
    url=f"{_RELEASES}/silero_vad.onnx",
    path=MODELS_DIR / "silero_vad.onnx",
    size_mb=1,
)

PARAKEET = Model(
    name="Parakeet TDT 0.6B v3 (int8)",
    url=f"{_RELEASES}/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2",
    path=MODELS_DIR / "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8",
    size_mb=487,
)

TITANET = Model(
    name="NeMo TitaNet large (speaker embeddings)",
    url="https://github.com/k2-fsa/sherpa-onnx/releases/download/"
    "speaker-recongition-models/nemo_en_titanet_large.onnx",  # sic: "recongition"
    path=MODELS_DIR / "nemo_en_titanet_large.onnx",
    size_mb=101,
)

ALL = (SILERO_VAD, PARAKEET, TITANET)


class ModelMissing(RuntimeError):
    pass


def require(model: Model) -> Path:
    if not model.path.exists():
        raise ModelMissing(f"{model.name} not found at {model.path}. Run `./puck.py setup` once.")
    return model.path


def setup(models: tuple[Model, ...] = ALL) -> None:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for model in models:
        if model.path.exists():
            print(f"ok       {model.name}: {model.path}")
            continue
        print(f"download {model.name} (~{model.size_mb} MB) from {model.url}")
        with tempfile.TemporaryDirectory(dir=MODELS_DIR) as tmp:
            tmp_file = Path(tmp) / Path(model.url).name
            _download(model.url, tmp_file)
            if tmp_file.name.endswith(".tar.bz2"):
                with tarfile.open(tmp_file, "r:bz2") as tar:
                    tar.extractall(tmp, filter="data")
                shutil.move(Path(tmp) / model.path.name, model.path)
            else:
                shutil.move(tmp_file, model.path)
        print(f"ok       {model.name}: {model.path}")


def _download(url: str, dest: Path) -> None:
    with urllib.request.urlopen(url) as resp, dest.open("wb") as out:
        total = int(resp.headers.get("Content-Length", 0))
        done = 0
        while chunk := resp.read(1 << 20):
            out.write(chunk)
            done += len(chunk)
            if total:
                print(f"\r  {done >> 20} / {total >> 20} MB", end="", flush=True)
        print()
