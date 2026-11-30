"""puck.toml: defaults, validation, the file --setup writes, and README coverage."""

import subprocess
import tomllib
from pathlib import Path

import pytest

from meeting_puck import config, models
from meeting_puck.config import Config, ConfigError, load, render

README = Path(__file__).resolve().parents[1] / "README.md"


def write(tmp_path, text):
    p = tmp_path / "puck.toml"
    p.write_text(text)
    return p


def test_missing_file_means_defaults(tmp_path):
    assert load(tmp_path / "nope.toml") == Config()


def test_partial_file_fills_defaults(tmp_path):
    cfg = load(write(tmp_path, '[transcribe]\nbackend = "onnx"\n[onnx]\nthreads = 3\n'))
    assert cfg == Config(backend="onnx", onnx_threads=3)


@pytest.mark.parametrize(
    "text",
    [
        '[transcribe]\nbackend = "gpu"\n',
        '[onnx]\nprovider = "cuda"\n',
        "[onnx]\nthreads = 0\n",
        "[onnx]\nthreads = 2.5\n",
        "[speakers]\nthreads = true\n",
        "[segments]\nmax_seconds = 1\n",
        '[segments]\nmax_seconds = "20"\n',
        "[onnx]\nthread = 4\n",  # typo
        "[other]\nx = 1\n",
        "backend = 'mlx'\n",  # not in a section
        "[onnx\n",  # not TOML
    ],
)
def test_bad_file_is_an_error_naming_the_file(tmp_path, text):
    p = write(tmp_path, text)
    with pytest.raises(ConfigError, match=str(p)):
        load(p)


def test_render_round_trips(tmp_path):
    cfg = Config(backend="onnx", onnx_threads=5, onnx_provider="coreml", max_segment_s=12)
    tomllib.loads(render(cfg))  # valid TOML
    assert load(write(tmp_path, render(cfg))) == cfg


def test_write_default_once(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "detect_threads", lambda: 7)
    p = tmp_path / "puck.toml"
    assert config.write_default(p)
    assert load(p).onnx_threads == 7
    p.write_text("[onnx]\nthreads = 2\n")
    assert not config.write_default(p)  # hand edits are kept
    assert load(p).onnx_threads == 2


def test_detect_threads(monkeypatch):
    def sysctl(*_a, **_k):
        return subprocess.CompletedProcess([], 0, stdout="8\n")

    monkeypatch.setattr(subprocess, "run", sysctl)
    assert config.detect_threads() == 6


def test_detect_threads_falls_back_to_cpu_count(monkeypatch):
    def fail(*_a, **_k):
        raise OSError

    monkeypatch.setattr(subprocess, "run", fail)
    monkeypatch.setattr(config.os, "cpu_count", lambda: 2)
    assert config.detect_threads() == 1


def test_models_needed_follow_backend():
    assert models.PARAKEET_MLX in models.needed(Config(backend="mlx"))
    assert models.PARAKEET not in models.needed(Config(backend="mlx"))
    assert models.PARAKEET in models.needed(Config(backend="onnx"))


def test_readme_documents_every_key():
    readme = README.read_text()
    assert "PUCK_CONFIG" in readme
    for section, key in config.KEYS:
        assert f"`{section}.{key}`" in readme, f"{section}.{key} missing from README"
