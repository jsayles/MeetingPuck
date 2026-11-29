import datetime as dt

from meeting_puck.writer import TranscriptWriter, hms, human, transcript_path

STARTED = dt.datetime(2026, 11, 29, 14, 0)


def test_formatting():
    assert hms(3725) == "01:02:05"
    assert human(42) == "42s"
    assert human(192) == "3m 12s"


def test_transcript_round_trip(tmp_path):
    path = transcript_path(tmp_path, STARTED)
    assert path.name == "2026-11-29 1400 Meeting.md"
    w = TranscriptWriter(path, STARTED, "parakeet", "puck (fw 2.1.1)")
    w.line(12, "Seat A (~45°)", "Hello.")
    # Lines are on disk before close, so a crash keeps them.
    assert "Hello." in path.read_text()
    w.paused(192)
    w.close(duration=2530, seats={"A": 45})
    text = path.read_text()
    assert "duration: 00:42:10" in text
    assert "seats: {A: 45}" in text
    assert "**[00:00:12] Seat A (~45°):** Hello." in text
    assert "*[paused 3m 12s]*" in text
    assert text.count("---\n") == 2


def test_no_overwrite(tmp_path):
    first = transcript_path(tmp_path, STARTED)
    first.write_text("x")
    assert transcript_path(tmp_path, STARTED).name == "2026-11-29 1400 Meeting 2.md"
