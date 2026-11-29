"""Find the puck's audio input."""

from __future__ import annotations

import sounddevice as sd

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
