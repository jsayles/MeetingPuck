"""Markdown transcript, written as the meeting goes.

Each line is appended and flushed straight away, so a crash keeps everything
transcribed so far. The frontmatter (duration, speakers) is filled in at the end.
"""

from __future__ import annotations

import datetime as dt
import os
import re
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
    """recordings/20261129_1400.md; a second session in the same minute gets _2."""
    stem = f"{started:%Y%m%d_%H%M}"
    path, n = out_dir / f"{stem}.md", 2
    while path.exists() or path.with_suffix(".wav").exists():
        path = out_dir / f"{stem}_{n}.md"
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
        self._f.write(self._frontmatter(duration=None, speakers=None))
        self._f.write(f"\n# Meeting {started:%Y-%m-%d %H:%M}\n\n")
        self._flush()

    def line(self, t: float, speaker: str, text: str) -> str:
        md = f"**[{hms(t)}] {speaker}:** {text}"
        self._write(md + "\n\n")
        return md

    def note(self, t: float, text: str) -> str:
        md = f"> **[{hms(t)}] Note:** {text}"
        self._write(md + "\n\n")
        return md

    def paused(self, seconds: float) -> str:
        md = f"*[paused {human(seconds)}]*"
        self._write(md + "\n\n")
        return md

    def close(
        self, duration: float, speakers: list[str], renames: dict[str, str] | None = None
    ) -> None:
        """Fill in the frontmatter and relabel lines written under an earlier label."""
        self._f.close()
        body = self.path.read_text(encoding="utf-8")
        end = body.index("\n---\n", 4) + len("\n---\n")
        body = body[end:]
        if renames:
            # Only the label at the start of a line: "**[00:00:01] Speaker 1 (~43°):**".
            pattern = re.compile(r"^(\*\*\[[\d:]+\] )(.+?)(?= \(~\d+°\):\*\*|:\*\*)", re.MULTILINE)
            body = pattern.sub(lambda m: m.group(1) + renames.get(m.group(2), m.group(2)), body)
        self.path.write_text(self._frontmatter(duration, speakers) + body, encoding="utf-8")

    def _frontmatter(self, duration: float | None, speakers: list[str] | None) -> str:
        who = "[" + ", ".join(speakers) + "]" if speakers is not None else "recording"
        return (
            "---\n"
            f"date: {self.started:%Y-%m-%dT%H:%M}\n"
            f"duration: {hms(duration) if duration is not None else 'recording'}\n"
            f"model: {self.model}\n"
            f"device: {self.device}\n"
            f"speakers: {who}\n"
            "---\n"
        )

    def _write(self, text: str) -> None:
        self._f.write(text)
        self._flush()

    def _flush(self) -> None:
        self._f.flush()
        os.fsync(self._f.fileno())
