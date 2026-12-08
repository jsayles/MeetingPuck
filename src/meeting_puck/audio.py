"""Find the puck's audio input, and read recorded audio files."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf

DEVICE_NAME = "reSpeaker XVF3800"
SAMPLE_RATE = 16_000
CHANNELS = 2

# Channel used for transcription. Spike on 2026-11-29: ch1 sits about 6 dB hotter
# than ch0 with a slightly wider speech-to-noise spread (36.4 vs 34.8 dB), and
# both sound fine. Per Seeed docs (unconfirmed for this build) ch0 is the
# "Conference" output and ch1 the "ASR" output.
TRANSCRIBE_CHANNEL = 1


def find_input() -> int:
    """Return the sounddevice index of the puck's input, matched by name."""
    for index, dev in enumerate(sd.query_devices()):
        if DEVICE_NAME.lower() in dev["name"].lower() and dev["max_input_channels"] >= CHANNELS:
            return index
    raise RuntimeError(f"No audio input named '{DEVICE_NAME}' with {CHANNELS} channels found.")


AFCONVERT = "/usr/bin/afconvert"  # built into macOS; reads m4a, wav, mp3, aiff, caf...


class ConvertError(RuntimeError):
    pass


def convert_cmd(src: Path, dst: Path) -> list[str]:
    """afconvert arguments: any audio macOS can read to 16 kHz mono 16-bit WAV."""
    return [AFCONVERT, "-f", "WAVE", "-d", f"LEI16@{SAMPLE_RATE}", "-c", "1", str(src), str(dst)]


def load_file(src: Path) -> np.ndarray:
    """Read an audio file as float32 mono at SAMPLE_RATE (through afconvert)."""
    with tempfile.TemporaryDirectory(prefix="puck-") as tmp:
        dst = Path(tmp) / "audio.wav"
        try:
            done = subprocess.run(convert_cmd(src, dst), capture_output=True, text=True)
        except FileNotFoundError:
            raise ConvertError(f"{AFCONVERT} not found (it comes with macOS)") from None
        if done.returncode != 0:
            why = (done.stderr or done.stdout).strip() or f"exit code {done.returncode}"
            raise ConvertError(f"Could not read {src}: {why}")
        samples, _ = sf.read(dst, dtype="float32", always_2d=False)
    return np.asarray(samples, np.float32)
