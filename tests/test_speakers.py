"""Speaker labelling with a fake voice embedder. No models needed."""

import numpy as np

from meeting_puck.speakers import SpeakerMap, angle_diff, circular_mean

SR = 16_000
VOICES = {"alice": np.array([1.0, 0.0, 0.0]), "bob": np.array([0.0, 1.0, 0.0])}


def clip(voice: str, seconds: float = 3.0) -> np.ndarray:
    """Fake audio that carries its voice id in the first sample."""
    x = np.zeros(int(seconds * SR), np.float32)
    x[0] = list(VOICES).index(voice) + 1
    return x


def fake_embed(samples, _sr):
    return VOICES[list(VOICES)[int(samples[0]) - 1]]


def test_angles():
    assert angle_diff(355, 5) == 10
    assert round(circular_mean([350, 10])) % 360 == 0
    assert circular_mean([]) is None


def test_same_voice_keeps_label_when_moving():
    m = SpeakerMap(fake_embed)
    a1 = m.assign(clip("alice"), SR, 0, [200])
    a2 = m.assign(clip("alice"), SR, 10, [70])  # moved across the table
    assert a1.speaker is a2.speaker
    assert a2.how == "voice" and a2.label == "Speaker 1 (~70°)"


def test_new_voice_gets_new_label():
    m = SpeakerMap(fake_embed)
    m.assign(clip("alice"), SR, 0, [200])
    b = m.assign(clip("bob"), SR, 5, [200])  # same spot, different voice
    assert b.speaker.number == 2 and b.how == "new voice"


def test_short_segment_uses_direction():
    m = SpeakerMap(fake_embed)
    m.assign(clip("alice"), SR, 0, [200])
    m.assign(clip("bob"), SR, 5, [90])
    short = m.assign(clip("alice", 0.5), SR, 8, [95])
    assert short.speaker.number == 2 and short.how == "direction"


def test_short_segment_with_no_match_is_unknown():
    m = SpeakerMap(fake_embed)
    a = m.assign(clip("alice", 0.5), SR, 0, [])
    assert a.speaker is None and a.label == "Speaker ?"
