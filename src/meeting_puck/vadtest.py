"""Guided test of the chip's speech detection against known ground truth.

The terminal walks you through phases (quiet, talk, noise, music). Every chip
reading is labelled with the phase it was taken in, so we can measure how each
chip signal behaves in speech and non-speech. Silero VAD runs on the same
recording afterwards as a known-good reference.
"""

from __future__ import annotations

import csv
import math
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
import usb.core

from meeting_puck import audio
from meeting_puck.models import SILERO_VAD, require
from meeting_puck.spike import Recorder
from meeting_puck.xvf import XVF3800

POLL_HZ = 20
SETTLE_S = 1.0  # ignore the first second of each phase (reaction time)
HOLD_S = 0.5  # hold time for the "held" signal variants
QUIET_MARGIN_DB = 10.0


@dataclass(frozen=True)
class Phase:
    kind: str  # quiet, talk, noise, music
    label: str
    seconds: float
    instruction: str


PHASES = (
    Phase("quiet", "quiet 1", 15, "Sit silently. No talking."),
    Phase("talk", "talk A", 15, "Talk normally from ONE side of the puck."),
    Phase("quiet", "quiet 2", 10, "Silence."),
    Phase("noise", "noise", 15, "No talking. Type, tap the table, rustle paper."),
    Phase("talk", "talk B", 15, "Move to the OPPOSITE side. Talk, with short pauses."),
    Phase("music", "music", 10, "No talking. Play music from your phone near the puck."),
    Phase("quiet", "quiet 3", 10, "Silence."),
)


@dataclass
class Row:
    t: float
    phase: Phase
    phase_t: float
    angle: int
    flag: bool
    energy: tuple[float, ...]
    selected_az: tuple[float, ...]
    level_db: float
    silero: bool = False
    held: dict[str, bool] = field(default_factory=dict)


def schedule(phases: tuple[Phase, ...]) -> list[tuple[float, Phase]]:
    out, start = [], 0.0
    for p in phases:
        out.append((start, p))
        start += p.seconds
    return out


def phase_at(sched: list[tuple[float, Phase]], t: float) -> tuple[Phase, float] | None:
    for start, p in sched:
        if start <= t < start + p.seconds:
            return p, t - start
    return None


def run(out_dir: Path, music: bool, scale: float) -> None:
    silero_path = require(SILERO_VAD)
    phases = tuple(
        Phase(p.kind, p.label, p.seconds * scale, p.instruction)
        for p in PHASES
        if music or p.kind != "music"
    )
    sched = schedule(phases)
    total = sum(p.seconds for p in phases)

    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    wav_path = out_dir / f"vadtest-{stamp}.wav"
    csv_path = out_dir / f"vadtest-{stamp}.csv"

    xvf = XVF3800.open()
    print(f"Puck firmware {xvf.version()}. Test takes {total:.0f} s.")
    print("Phases:")
    for p in phases:
        print(f"  {p.label:8s} {p.seconds:4.0f} s  {p.instruction}")
    for n in range(5, 0, -1):
        print(f"\rStarting in {n}...", end="", flush=True)
        time.sleep(1)
    print()

    rec = Recorder()
    rows: list[Row] = []
    failed_polls = 0
    current: Phase | None = None
    stream = sd.InputStream(
        device=audio.find_input(),
        channels=audio.CHANNELS,
        samplerate=audio.SAMPLE_RATE,
        dtype="float32",
        callback=rec.callback,
    )
    try:
        with stream:
            while True:
                time.sleep(1 / POLL_HZ)
                t = rec.timeline(time.monotonic())
                if t is None:
                    continue
                at = phase_at(sched, t)
                if at is None:
                    break
                phase, phase_t = at
                if phase is not current:
                    current = phase
                    print(f"\n>>> {phase.label.upper()}: {phase.instruction}")
                left = phase.seconds - phase_t
                print(f"\r    {left:4.1f} s left ", end="", flush=True)

                try:
                    angle, flag = xvf.doa()
                    energy = xvf.speech_energy()
                    selected_az = xvf.read("AUDIO_MGR_SELECTED_AZIMUTHS")
                except usb.core.USBError as e:
                    failed_polls += 1
                    print(f"\n    USB read failed at {t:.1f} s ({e}); skipping this reading")
                    continue
                rows.append(
                    Row(
                        t=t,
                        phase=phase,
                        phase_t=phase_t,
                        angle=angle,
                        flag=flag,
                        energy=energy,
                        selected_az=selected_az,
                        level_db=rec.level_db[audio.TRANSCRIBE_CHANNEL],
                    )
                )
    except KeyboardInterrupt:
        print("\nStopped early. Analysing what was recorded.")
    finally:
        xvf.close()
    print(
        f"\nDone recording. {len(rows)} readings, {xvf.io_errors} USB errors recovered by "
        f"retry, {failed_polls} readings skipped."
    )
    print("Running Silero VAD on the recording...")

    data = np.concatenate(rec.blocks) if rec.blocks else np.zeros((0, audio.CHANNELS), "float32")
    sf.write(wav_path, data, audio.SAMPLE_RATE, subtype="PCM_24")

    times, speech = silero_track(data[:, audio.TRANSCRIBE_CHANNEL], silero_path)
    for r in rows:
        i = int(np.searchsorted(times, r.t, side="right")) - 1
        r.silero = bool(speech[i]) if i >= 0 else False

    signals = make_signals(rows)
    _write_csv(csv_path, rows, signals)
    print_report(rows, signals)
    print(f"\nWAV: {wav_path}\nCSV: {csv_path}")


def silero_track(samples: np.ndarray, model_path: Path) -> tuple[np.ndarray, np.ndarray]:
    """Run Silero VAD over a mono 16 kHz signal. Returns window end times and speech flags."""
    import sherpa_onnx

    cfg = sherpa_onnx.VadModelConfig()
    cfg.silero_vad.model = str(model_path)
    cfg.silero_vad.threshold = 0.5
    cfg.silero_vad.min_silence_duration = 0.25
    cfg.silero_vad.min_speech_duration = 0.25
    cfg.sample_rate = audio.SAMPLE_RATE
    vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=30)
    win = cfg.silero_vad.window_size
    samples = np.ascontiguousarray(samples, dtype=np.float32)
    times, flags = [], []
    for i in range(0, len(samples) - win + 1, win):
        vad.accept_waveform(samples[i : i + win])
        times.append((i + win) / audio.SAMPLE_RATE)
        flags.append(vad.is_speech_detected())
        while not vad.empty():
            vad.pop()
    return np.array(times), np.array(flags, dtype=bool)


# Analysis


def _hold(rows: list[Row], raw: list[bool], hold_s: float) -> list[bool]:
    out, last_on = [], -math.inf
    for r, on in zip(rows, raw, strict=True):
        if on:
            last_on = r.t
        out.append(r.t - last_on <= hold_s)
    return out


def make_signals(rows: list[Row]) -> dict[str, list[bool]]:
    quiet = [r.level_db for r in rows if r.phase.kind == "quiet" and r.phase_t >= SETTLE_S]
    floor = float(np.median(quiet)) if quiet else -60.0
    energy_any = [max(r.energy) > 0 for r in rows]
    signals: dict[str, list[bool]] = {
        "chip flag (DOA_VALUE)": [r.flag for r in rows],
        "energy auto beam > 0": [r.energy[3] > 0 for r in rows],
        "energy any beam > 0": energy_any,
        f"energy any beam, {HOLD_S}s hold": _hold(rows, energy_any, HOLD_S),
        "selected azimuth not NaN": [not math.isnan(r.selected_az[0]) for r in rows],
        "flag AND energy held": [],
        f"level > quiet + {QUIET_MARGIN_DB:.0f} dB": [
            r.level_db > floor + QUIET_MARGIN_DB for r in rows
        ],
        "Silero VAD (reference)": [r.silero for r in rows],
    }
    signals["flag AND energy held"] = [
        f and e
        for f, e in zip(
            signals["chip flag (DOA_VALUE)"],
            signals[f"energy any beam, {HOLD_S}s hold"],
            strict=True,
        )
    ]
    return signals


@dataclass
class Stats:
    on_pct: dict[str, float]  # by phase kind
    hangover_s: float | None
    gaps_in_talk_b: int


def stats(rows: list[Row], on: list[bool]) -> Stats:
    on_pct = {}
    for kind in ("talk", "quiet", "noise", "music"):
        vals = [
            o
            for r, o in zip(rows, on, strict=True)
            if r.phase.kind == kind and r.phase_t >= SETTLE_S
        ]
        on_pct[kind] = 100.0 * sum(vals) / len(vals) if vals else float("nan")
    return Stats(on_pct, _hangover(rows, on), _gaps(rows, on, "talk B"))


def _hangover(rows: list[Row], on: list[bool]) -> float | None:
    """Mean time from the end of a talk phase until the signal goes off for at least 0.5 s."""
    results = []
    for i in range(1, len(rows)):
        if rows[i - 1].phase.kind == "talk" and rows[i].phase.kind != "talk":
            end = rows[i].t
            off_since = None
            for r, o in zip(rows[i:], on[i:], strict=True):
                if o:
                    off_since = None
                elif off_since is None:
                    off_since = r.t
                elif r.t - off_since >= 0.5:
                    results.append(max(0.0, off_since - end))
                    break
    return sum(results) / len(results) if results else None


def _gaps(rows: list[Row], on: list[bool], label: str) -> int:
    seq = [o for r, o in zip(rows, on, strict=True) if r.phase.label == label]
    return sum(1 for a, b in zip(seq, seq[1:], strict=False) if a and not b)


def print_report(rows: list[Row], signals: dict[str, list[bool]]) -> None:
    print("\n=== Speech detection by phase (percent of readings that say 'speech') ===")
    print(
        "Good VAD: high in talk, low in quiet/noise/music, short hangover, some gaps in talk B.\n"
    )
    cols = " ".join(f"{c:>6s}" for c in ("talk", "quiet", "noise", "music"))
    head = f"{'signal':34s} {cols} {'hang s':>7s} {'gaps B':>7s}"
    print(head)
    print("-" * len(head))
    for name, on in signals.items():
        s = stats(rows, on)
        hang = f"{s.hangover_s:7.2f}" if s.hangover_s is not None else "     --"
        cols = " ".join(f"{s.on_pct[k]:6.0f}" for k in ("talk", "quiet", "noise", "music"))
        print(f"{name:34s} {cols} {hang} {s.gaps_in_talk_b:7d}")


def _write_csv(path: Path, rows: list[Row], signals: dict[str, list[bool]]) -> None:
    names = list(signals)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "t",
                "phase",
                "phase_t",
                "doa_deg",
                "flag",
                "e_beam1",
                "e_beam2",
                "e_free",
                "e_auto",
                "sel_az0",
                "sel_az1",
                "ch1_db",
                *names,
            ]
        )
        for i, r in enumerate(rows):
            w.writerow(
                [
                    f"{r.t:.3f}",
                    r.phase.label,
                    f"{r.phase_t:.2f}",
                    r.angle,
                    int(r.flag),
                    *(f"{e:.4g}" for e in r.energy),
                    *(f"{a:.4f}" for a in r.selected_az),
                    f"{r.level_db:.1f}",
                    *(int(signals[n][i]) for n in names),
                ]
            )
