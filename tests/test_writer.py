import datetime as dt

from meeting_puck.writer import TranscriptWriter, hms, human, transcript_path

STARTED = dt.datetime(2026, 11, 29, 14, 0)


def test_formatting():
    assert hms(3725) == "01:02:05"
    assert human(42) == "42s"
    assert human(192) == "3m 12s"


def test_transcript_round_trip(tmp_path):
    path = transcript_path(tmp_path, STARTED)
    assert path.name == "20261129_1400.md"
    w = TranscriptWriter(path, STARTED, "parakeet", "puck (fw 2.1.1)")
    w.line(12, "Speaker 1 (~45°)", "Hello.")
    # Lines are on disk before close, so a crash keeps them.
    assert "Hello." in path.read_text()
    w.paused(192)
    w.close(duration=2530, speakers=["Speaker 1", "Speaker 2"])
    text = path.read_text()
    assert "duration: 00:42:10" in text
    assert "speakers: [Speaker 1, Speaker 2]" in text
    assert "**[00:00:12] Speaker 1 (~45°):** Hello." in text
    assert "*[paused 3m 12s]*" in text
    assert text.count("---\n") == 2


def test_no_overwrite(tmp_path):
    first = transcript_path(tmp_path, STARTED)
    first.write_text("x")
    assert transcript_path(tmp_path, STARTED).name == "20261129_1400_2.md"


def test_rename_earlier_lines(tmp_path):
    w = TranscriptWriter(transcript_path(tmp_path, STARTED), STARTED, "m", "d")
    w.line(1, "Speaker 1 (~43°)", "Okay.")
    w.line(5, "Speaker 1 (~43°)", "This is Jacob Sales.")
    w.line(9, "Speaker 10", "Hi.")
    w.line(12, "Jacob Sayles (~43°)", "Speaker 1 said hello.")
    w.close(duration=20, speakers=["Jacob Sayles"], renames={"Speaker 1": "Jacob Sayles"})
    text = w.path.read_text()
    assert "**[00:00:01] Jacob Sayles (~43°):** Okay." in text
    assert "**[00:00:05] Jacob Sayles (~43°):** This is Jacob Sales." in text
    assert "**[00:00:09] Speaker 10:** Hi." in text  # not Speaker 1
    assert "Speaker 1 said hello." in text  # spoken text is never rewritten
    assert "speakers: [Jacob Sayles]" in text


def test_relabel_named_speaker(tmp_path):
    w = TranscriptWriter(transcript_path(tmp_path, STARTED), STARTED, "m", "d")
    w.line(1, "Speaker 2 (~170°)", "Hi.")
    w.line(4, "Jacob Sales (~170°)", "Jacob Sales here.")
    w.line(7, "Speaker 2", "No angle.")
    w.close(duration=9, speakers=["Katie"], renames={"Speaker 2": "Katie", "Jacob Sales": "Katie"})
    text = w.path.read_text()
    assert "**[00:00:01] Katie (~170°):** Hi." in text
    assert "**[00:00:04] Katie (~170°):** Jacob Sales here." in text  # spoken text untouched
    assert "**[00:00:07] Katie:** No angle." in text


def test_note_is_not_relabelled(tmp_path):
    w = TranscriptWriter(transcript_path(tmp_path, STARTED), STARTED, "m", "d")
    w.note(65, "Speaker 1 owns the follow-up")
    w.close(duration=70, speakers=["Katie"], renames={"Speaker 1": "Katie"})
    assert "> **[00:01:05] Note:** Speaker 1 owns the follow-up" in w.path.read_text()
