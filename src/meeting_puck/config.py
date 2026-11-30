"""Settings in puck.toml. `./puck.py --setup` writes it once; edit it by hand after that.

The file lives next to puck.py unless PUCK_CONFIG points elsewhere. A missing
file or key means the default. An unknown key or a bad value is an error, so a
typo never silently does nothing. README.md ("Configuration") documents every key.
"""

from __future__ import annotations

import os
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path

CONFIG_PATH = Path(os.environ.get("PUCK_CONFIG", Path(__file__).resolve().parents[2] / "puck.toml"))

BACKENDS = ("mlx", "onnx")
PROVIDERS = ("cpu", "coreml")


class ConfigError(ValueError):
    pass


def detect_threads() -> int:
    """ONNX threads: performance cores minus 2 (room for TitaNet and the main loop)."""
    try:
        out = subprocess.run(
            ["sysctl", "-n", "hw.perflevel0.physicalcpu"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        cores = int(out.strip())
    except OSError, subprocess.CalledProcessError, ValueError:
        cores = os.cpu_count() or 1
    return max(1, cores - 2)


@dataclass(frozen=True)
class Config:
    backend: str = "mlx"
    onnx_threads: int = 6
    onnx_provider: str = "cpu"
    max_segment_s: float = 20.0
    speaker_threads: int = 4


# (section, key) -> Config field. The README test walks this table.
KEYS = {
    ("transcribe", "backend"): "backend",
    ("onnx", "threads"): "onnx_threads",
    ("onnx", "provider"): "onnx_provider",
    ("segments", "max_seconds"): "max_segment_s",
    ("speakers", "threads"): "speaker_threads",
}


def _check(cfg: Config, where: Path) -> Config:
    def bad(key: str, why: str) -> ConfigError:
        return ConfigError(f"{where}: {key} {why}")

    if cfg.backend not in BACKENDS:
        raise bad("transcribe.backend", f"must be one of {', '.join(BACKENDS)}")
    if cfg.onnx_provider not in PROVIDERS:
        raise bad("onnx.provider", f"must be one of {', '.join(PROVIDERS)}")
    for key, value in (
        ("onnx.threads", cfg.onnx_threads),
        ("speakers.threads", cfg.speaker_threads),
    ):
        if type(value) is not int or value < 1:
            raise bad(key, "must be a whole number, at least 1")
    if type(cfg.max_segment_s) not in (int, float) or not 2 <= cfg.max_segment_s <= 120:
        raise bad("segments.max_seconds", "must be a number from 2 to 120")
    return cfg


def load(path: Path = CONFIG_PATH) -> Config:
    if not path.exists():
        return Config()
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from None
    values = {}
    for section, table in data.items():
        if not isinstance(table, dict):
            raise ConfigError(f"{path}: unknown setting {section}")
        for key, value in table.items():
            field = KEYS.get((section, key))
            if field is None:
                raise ConfigError(f"{path}: unknown setting {section}.{key}")
            values[field] = value
    return _check(Config(**values), path)


def render(cfg: Config) -> str:
    return f"""\
# Meeting Puck settings. Written once by ./puck.py --setup; edit freely.
# Every key is described in README.md ("Configuration").

[transcribe]
# "mlx" (Parakeet on the Apple GPU) or "onnx" (Parakeet int8 via sherpa-onnx).
# Run ./puck.py --setup after switching, to download that backend's model.
backend = "{cfg.backend}"

[onnx]
# Used only with backend = "onnx". --setup picks performance cores minus 2.
threads = {cfg.onnx_threads}
# "cpu", or "coreml" (experimental).
provider = "{cfg.onnx_provider}"

[segments]
# Longest speech segment, in seconds, before a forced cut.
max_seconds = {float(cfg.max_segment_s)}

[speakers]
# Threads for the TitaNet voiceprints. They run while Parakeet transcribes:
# with onnx, keep onnx.threads + this near the number of performance cores.
threads = {cfg.speaker_threads}
"""


def write_default(path: Path = CONFIG_PATH) -> bool:
    """Write puck.toml with this machine's thread count. False if it already exists."""
    if path.exists():
        return False
    path.write_text(render(Config(onnx_threads=detect_threads())))
    return True
