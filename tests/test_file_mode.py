"""File mode: a named speaker keeps their name (no models or device needed)."""

import queue
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from meeting_puck.names import KnownNames
from meeting_puck.segmenter import Segment
from meeting_puck.session import _Clock, _Line, _work_loop
from meeting_puck.speakers import Assignment, Speaker


class FakeSpeakers:
    """One voice, always the same speaker."""

    def __init__(self):
        self.one = Speaker(1)
        self.speakers = [self.one]
        self.open = True

    def voiceprint(self, samples, sr):
        return np.ones(3, np.float32)

    def assign_voice(self, voice, t, angles):
        return Assignment(self.one, None, "voice", 0.9)


class FakeTranscriber:
    def __init__(self, texts):
        self.texts = iter(texts)

    def transcribe(self, samples, sr):
        return next(self.texts)


class FakeWriter:
    def __init__(self):
        self.lines = []

    def line(self, t, speaker, text):
        self.lines.append(speaker)
        return f"{speaker}: {text}"


class FakeConsole:
    def line(self, text):
        pass


def run(texts, keep_names):
    work = queue.Queue()
    for i in range(len(texts)):
        work.put(_Line(Segment(float(i), i + 0.5, np.zeros(8000, np.float32)), []))
    work.put(None)
    speakers, writer = FakeSpeakers(), FakeWriter()
    intro = threading.Event()
    intro.set()
    clock = _Clock()
    clock.t0 = 0.0
    with ThreadPoolExecutor(max_workers=1) as voices:
        _work_loop(
            work,
            FakeTranscriber(texts),
            speakers,
            writer,
            FakeConsole(),
            intro,
            KnownNames([]),
            clock,
            voices,
            keep_names,
        )
    return speakers.one, writer.lines


TEXTS = ["Hi, I'm Priya.", "Thanks. This is Jacob calling in."]


def test_file_mode_keeps_first_name():
    speaker, lines = run(TEXTS, keep_names=True)
    assert speaker.label == "Priya" and lines == ["Priya", "Priya"]


def test_live_mode_still_renames_during_introductions():
    speaker, lines = run(TEXTS, keep_names=False)
    assert speaker.label == "Jacob" and lines == ["Priya", "Jacob"]
