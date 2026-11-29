"""Spike: record N seconds from the puck to WAV while logging DoA, VAD and mute state.

Answers the open hardware questions before the real app is built:
  1. Do DoA/VAD reads over USB work while audio streams?
  2. Does a press of the onboard mute button show up on the mute line (GPO X0D30)?
  3. Does muting from the Mac actually silence the audio, not just light the LED?
  4. Which of the two channels sounds better for speech? (listen to the WAV)

Everything is on one timeline: seconds since the first audio sample.
"""

from __future__ import annotations

import csv
import math
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf

from meeting_puck import audio
from meeting_puck.xvf import XVF3800

POLL_HZ = 10
MUTE_TEST_START = 10.0
MUTE_TEST_END = 13.0


@dataclass
class Sample:
    t: float
    angle: int
    speech: bool
    energy: float  # auto-select beam
    muted: bool
    button_down: bool
    level_db: tuple[float, float]


class Recorder:
    """Collects audio blocks from the sounddevice callback thread."""

    def __init__(self) -> None:
        self.blocks: list[np.ndarray] = []
        self.frames = 0
        self.t0: float | None = None  # monotonic time of the first sample
        self.level_db = (-120.0, -120.0)
        self.overflows = 0
        self.lock = threading.Lock()

    def callback(self, indata, frames, _time_info, status) -> None:
        now = time.monotonic()
        if status.input_overflow:
            self.overflows += 1
        block = indata.copy()
        rms = np.sqrt(np.mean(block.astype(np.float64) ** 2, axis=0))
        with self.lock:
            if self.t0 is None:
                self.t0 = now - frames / audio.SAMPLE_RATE
            self.blocks.append(block)
            self.frames += frames
            self.level_db = tuple(_db(x) for x in rms)

    def elapsed(self) -> float:
        with self.lock:
            return self.frames / audio.SAMPLE_RATE

    def timeline(self, now: float) -> float | None:
        with self.lock:
            return None if self.t0 is None else now - self.t0


def _db(rms: float) -> float:
    return 20 * math.log10(rms) if rms > 1e-6 else -120.0


def run(seconds: float, out_dir: Path, mute_test: bool) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    wav_path = out_dir / f"spike-{stamp}.wav"
    csv_path = out_dir / f"spike-{stamp}.csv"

    xvf = XVF3800.open()
    print(f"Puck firmware {xvf.version()}")
    device = audio.find_input()
    print(f"Audio input #{device}: {sd.query_devices(device)['name']}")
    print(f"Recording {seconds:.0f} s to {wav_path}")
    print("Talk from different sides of the puck. Press the hardware mute button once or twice.")
    if mute_test:
        print(
            f"Mute test: the Mac mutes the puck from {MUTE_TEST_START:.0f} s "
            f"to {MUTE_TEST_END:.0f} s."
        )
    print()

    rec = Recorder()
    samples: list[Sample] = []
    we_muted = False
    last_print = -1.0
    last_state: tuple[bool, bool] | None = None

    stream = sd.InputStream(
        device=device,
        channels=audio.CHANNELS,
        samplerate=audio.SAMPLE_RATE,
        dtype="float32",
        callback=rec.callback,
    )
    try:
        with stream:
            while rec.elapsed() < seconds:
                time.sleep(1 / POLL_HZ)
                t = rec.timeline(time.monotonic())
                if t is None:
                    continue

                if mute_test:
                    want = MUTE_TEST_START <= t < MUTE_TEST_END
                    if want != we_muted:
                        xvf.set_muted(want)
                        we_muted = want
                        print(f"[{t:6.1f}s] Mac set mute {'ON' if want else 'OFF'}")

                angle, speech = xvf.doa()
                s = Sample(
                    t=t,
                    angle=angle,
                    speech=speech,
                    energy=xvf.speech_energy()[3],
                    muted=xvf.is_muted(),
                    button_down=xvf.button_down(),
                    level_db=rec.level_db,
                )
                samples.append(s)

                state = (s.muted, s.button_down)
                if state != last_state or t - last_print >= 1.0:
                    _print_sample(s, changed=state != last_state and last_state is not None)
                    last_print = t
                    last_state = state
    except KeyboardInterrupt:
        print("\nStopped early. Saving what was recorded.")
    finally:
        if we_muted:
            xvf.set_muted(False)
        xvf.close()

    data = np.concatenate(rec.blocks) if rec.blocks else np.zeros((0, audio.CHANNELS))
    sf.write(wav_path, data, audio.SAMPLE_RATE, subtype="PCM_24")
    _write_csv(csv_path, samples)
    _summary(samples, data, rec.overflows, wav_path, csv_path)


def _print_sample(s: Sample, changed: bool) -> None:
    mark = "*" if changed else " "
    print(
        f"{mark}[{s.t:6.1f}s] doa={s.angle:3d}° speech={int(s.speech)} energy={s.energy:8.4f} "
        f"muted={int(s.muted)} button={'DOWN' if s.button_down else 'up  '} "
        f"level ch0={s.level_db[0]:6.1f} dB ch1={s.level_db[1]:6.1f} dB"
    )


def _write_csv(path: Path, samples: list[Sample]) -> None:
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "doa_deg", "speech", "energy", "muted", "button_down", "ch0_db", "ch1_db"])
        for s in samples:
            w.writerow(
                [
                    f"{s.t:.3f}",
                    s.angle,
                    int(s.speech),
                    f"{s.energy:.5f}",
                    int(s.muted),
                    int(s.button_down),
                    f"{s.level_db[0]:.1f}",
                    f"{s.level_db[1]:.1f}",
                ]
            )


def _summary(samples, data, overflows, wav_path, csv_path) -> None:
    print("\n=== Summary ===")
    print(f"Audio: {len(data) / audio.SAMPLE_RATE:.1f} s, {overflows} input overflow(s)")
    print(f"Control reads: {len(samples)} polls")
    if not samples:
        return

    speech = [s for s in samples if s.speech]
    print(f"Chip VAD: speech in {len(speech)}/{len(samples)} polls")

    if speech:
        sectors = [0] * 12  # one per LED, 30° each
        for s in speech:
            sectors[(s.angle % 360) // 30] += 1
        print("DoA during speech, by 30° sector:")
        for i, n in enumerate(sectors):
            if n:
                print(f"  {i * 30:3d}-{i * 30 + 29:3d}°  {'#' * n} {n}")

    muted = [s for s in samples if s.muted]
    live = [s for s in samples if not s.muted]
    if muted and live:
        for ch in (0, 1):
            m = np.median([s.level_db[ch] for s in muted])
            u = np.median([s.level_db[ch] for s in live])
            print(f"Level ch{ch}: median {u:6.1f} dB live, {m:6.1f} dB muted")
    else:
        print("Mute line never changed during the recording.")

    presses = sum(
        1 for a, b in zip(samples, samples[1:], strict=False) if b.button_down and not a.button_down
    )
    flips = sum(1 for a, b in zip(samples, samples[1:], strict=False) if a.muted != b.muted)
    print(f"Button presses seen: {presses}. Mute line changes seen: {flips}.")
    print(f"\nWAV: {wav_path}\nCSV: {csv_path}")
