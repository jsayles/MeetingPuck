"""Markdown transcript, written as the meeting goes.

Each line is appended and flushed straight away, so a crash keeps everything
transcribed so far. The frontmatter (duration, seats) is filled in at the end.
"""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path


def hms(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def human(seconds: float) -> str:
    s = max(0, round(seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60:02d}s"
    return f"{s // 3600}h {s % 3600 // 60:02d}m"


def transcript_path(out_dir: Path, started: dt.datetime) -> Path:
    base = out_dir / f"{started:%Y-%m-%d %H%M} Meeting.md"
    path, n = base, 2
    while path.exists():
        path = base.with_name(f"{base.stem} {n}.md")
        n += 1
    return path


class TranscriptWriter:
    def __init__(self, path: Path, started: dt.datetime, model: str, device: str):
        self.path = path
        self.started = started
        self.model = model
        self.device = device
        path.parent.mkdir(parents=True, exist_ok=True)
        self._f = path.open("w", encoding="utf-8")
        self._f.write(self._frontmatter(duration=None, seats=None))
        self._f.write(f"\n# Meeting {started:%Y-%m-%d %H:%M}\n\n")
        self._flush()

    def line(self, t: float, speaker: str, text: str) -> str:
        md = f"**[{hms(t)}] {speaker}:** {text}"
        self._write(md + "\n\n")
        return md

    def paused(self, seconds: float) -> str:
        md = f"*[paused {human(seconds)}]*"
        self._write(md + "\n\n")
        return md

    def close(self, duration: float, seats: dict[str, int]) -> None:
        self._f.close()
        body = self.path.read_text(encoding="utf-8")
        end = body.index("\n---\n", 4) + len("\n---\n")
        self.path.write_text(self._frontmatter(duration, seats) + body[end:], encoding="utf-8")

    def _frontmatter(self, duration: float | None, seats: dict[str, int] | None) -> str:
        seat_str = "{" + ", ".join(f"{k}: {v}" for k, v in seats.items()) + "}" if seats else "{}"
        return (
            "---\n"
            f"date: {self.started:%Y-%m-%dT%H:%M}\n"
            f"duration: {hms(duration) if duration is not None else 'recording'}\n"
            f"model: {self.model}\n"
            f"device: {self.device}\n"
            f"seats: {seat_str}\n"
            "---\n"
        )

    def _write(self, text: str) -> None:
        self._f.write(text)
        self._flush()

    def _flush(self) -> None:
        self._f.flush()
        os.fsync(self._f.fileno())
