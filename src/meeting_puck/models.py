"""Local model files. `./puck.py --setup` downloads them once; runtime only reads them.

The ONNX models come from sherpa-onnx GitHub releases, the MLX Parakeet from
Hugging Face (plain downloads: no account, no token, no ~/.cache). They live in
<project>/models/ unless PUCK_MODELS points elsewhere.
"""

from __future__ import annotations

import os
import shutil
import tarfile
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from meeting_puck.config import Config

_RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models"

MODELS_DIR = Path(os.environ.get("PUCK_MODELS", Path(__file__).resolve().parents[2] / "models"))


@dataclass(frozen=True)
class Model:
    name: str
    url: str
    path: Path  # file (single download) or folder (extracted archive, or `files`)
    size_mb: int
    files: tuple[str, ...] = ()  # set: download url/<file> for each into the folder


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

PARAKEET_MLX = Model(
    name="Parakeet TDT 0.6B v3 (MLX)",
    url="https://huggingface.co/mlx-community/parakeet-tdt-0.6b-v3/resolve/main",
    path=MODELS_DIR / "parakeet-tdt-0.6b-v3-mlx",
    size_mb=2510,
    files=("config.json", "model.safetensors"),
)

ALL = (SILERO_VAD, PARAKEET, PARAKEET_MLX, TITANET)


def parakeet_for(cfg: Config) -> Model:
    return PARAKEET_MLX if cfg.backend == "mlx" else PARAKEET


def needed(cfg: Config) -> tuple[Model, ...]:
    """The models a session with this config reads."""
    return (SILERO_VAD, parakeet_for(cfg), TITANET)


class ModelMissing(RuntimeError):
    pass


def require(model: Model) -> Path:
    if not model.path.exists():
        raise ModelMissing(f"{model.name} not found at {model.path}. Run `./puck.py --setup`.")
    return model.path


def setup(models: tuple[Model, ...] = ALL) -> None:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for model in models:
        if not model.path.exists():
            print(f"download {model.name} (~{model.size_mb} MB) from {model.url}")
            with tempfile.TemporaryDirectory(dir=MODELS_DIR) as tmp:
                _fetch(model, Path(tmp))
        print(f"ok       {model.name}: {model.path}")


def _fetch(model: Model, tmp: Path) -> None:
    """Download into tmp, then move into place, so a failed download leaves nothing."""
    if model.files:
        folder = tmp / model.path.name
        folder.mkdir()
        for name in model.files:
            _download(f"{model.url}/{name}", folder / name)
        shutil.move(folder, model.path)
        return
    tmp_file = tmp / Path(model.url).name
    _download(model.url, tmp_file)
    if tmp_file.name.endswith(".tar.bz2"):
        with tarfile.open(tmp_file, "r:bz2") as tar:
            tar.extractall(tmp, filter="data")
        shutil.move(tmp / model.path.name, model.path)
    else:
        shutil.move(tmp_file, model.path)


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
