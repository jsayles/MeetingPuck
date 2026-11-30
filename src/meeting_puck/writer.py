"""Markdown transcript, written as the meeting goes.

Each line is appended and flushed straight away, so a crash keeps everything
transcribed so far. The frontmatter (duration, speakers) is filled in at the end.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
from pathlib import Path

from meeting_puck import __version__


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


def slug(title: str, limit: int = 60) -> str:
    """ "Weekly meeting!" -> "weekly_meeting". Safe in any file system."""
    return re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:limit].rstrip("_")


def local_timezone_name(when: dt.datetime) -> str:
    """IANA name (America/Los_Angeles) from macOS's /etc/localtime, else the abbreviation."""
    try:
        target = os.readlink("/etc/localtime")
        if "zoneinfo/" in target:
            return target.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    return when.tzname() or "local"


def transcript_path(out_dir: Path, started: dt.datetime, title: str | None = None) -> Path:
    """recordings/20261130_1405_weekly_meeting.md; a second one in the same minute gets _2."""
    stem = f"{started:%Y%m%d_%H%M}"
    if title and slug(title):
        stem += "_" + slug(title)
    path, n = out_dir / f"{stem}.md", 2
    while path.exists() or path.with_suffix(".wav").exists():
        path = out_dir / f"{stem}_{n}.md"
        n += 1
    return path


class TranscriptWriter:
    def __init__(
        self,
        path: Path,
        started: dt.datetime,
        model: str,
        device: str,
        title: str | None = None,
    ):
        """`started` should be timezone-aware (datetime.now().astimezone())."""
        self.path = path
        self.started = started
        self.model = model
        self.device = device
        self.title = title
        self.timezone = local_timezone_name(started)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._f = path.open("w", encoding="utf-8")
        self._f.write(self._frontmatter(duration=None, speakers=None))
        heading = f"{title}, " if title else "Meeting "
        self._f.write(f"\n# {heading}{started:%Y-%m-%d %H:%M}\n\n")
        self._flush()

    def discard(self) -> None:
        """Delete the file (a session that never started recording)."""
        self._f.close()
        self.path.unlink(missing_ok=True)

    # Each writer method puts Markdown in the file and returns the same line as
    # plain text for the terminal (no ** or * there).

    def line(self, t: float, speaker: str, text: str) -> str:
        """Writes "**[00:00:12] Jacob (~43°):** text". Returns it without the bold."""
        self._write(f"**[{hms(t)}] {speaker}:** {text}\n\n")
        return f"[{hms(t)}] {speaker}: {text}"

    def note(self, t: float, text: str) -> str:
        """Writes "> [00:00:28] Note: text" (a quote block, not bold, so relabelling
        never touches it). Returns the plain line for the terminal."""
        plain = f"[{hms(t)}] Note: {text}"
        self._write(f"> {plain}\n\n")
        return plain

    def paused(self, seconds: float) -> str:
        """Writes "*[paused 3m 12s]*" (italic). Returns it without the asterisks."""
        plain = f"[paused {human(seconds)}]"
        self._write(f"*{plain}*\n\n")
        return plain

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
        title = f"title: {json.dumps(self.title, ensure_ascii=False)}\n" if self.title else ""
        return (
            "---\n"
            f"{title}"
            f"date: {self.started.isoformat(timespec='minutes')}\n"
            f"timezone: {self.timezone}\n"
            f"duration: {hms(duration) if duration is not None else 'recording'}\n"
            f"puck_version: {__version__}\n"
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
