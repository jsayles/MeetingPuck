"""Reading recorded audio files (file mode)."""

import os
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from meeting_puck import audio
from meeting_puck.session import file_started


def test_convert_cmd():
    cmd = audio.convert_cmd(Path("in.m4a"), Path("out.wav"))
    assert cmd == [
        "/usr/bin/afconvert",
        "-f",
        "WAVE",
        "-d",
        "LEI16@16000",
        "-c",
        "1",
        "in.m4a",
        "out.wav",
    ]


@pytest.mark.skipif(not Path(audio.AFCONVERT).exists(), reason="needs macOS afconvert")
def test_load_file_resamples_to_16k_mono(tmp_path):
    src = tmp_path / "stereo.wav"
    t = np.arange(44_100 * 2) / 44_100
    tone = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    sf.write(src, np.stack([tone, tone], axis=1), 44_100)
    samples = audio.load_file(src)
    assert samples.ndim == 1 and samples.dtype == np.float32
    assert abs(len(samples) - 2 * audio.SAMPLE_RATE) < 200


@pytest.mark.skipif(not Path(audio.AFCONVERT).exists(), reason="needs macOS afconvert")
def test_load_file_rejects_non_audio(tmp_path):
    src = tmp_path / "notes.m4a"
    src.write_text("not audio")
    with pytest.raises(audio.ConvertError, match="Could not read"):
        audio.load_file(src)


def test_file_started_is_mtime_minus_length(tmp_path):
    src = tmp_path / "a.wav"
    src.write_bytes(b"")
    os.utime(src, (1_800_000_000, 1_800_000_000))
    started = file_started(src, 600.0)
    assert started.timestamp() == 1_800_000_000 - 600
    assert started.tzinfo is not None
