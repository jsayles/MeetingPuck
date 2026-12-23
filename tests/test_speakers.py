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


VOICES["carol"] = np.array([0.0, 0.0, 1.0])
VOICES["alice-ish"] = np.array([0.8, 0.0, 0.6])  # similarity 0.8 to alice
VOICES["far"] = np.array([0.3, 0.3, 0.905])  # weak match to everyone


def test_closed_roster_adds_nobody():
    m = SpeakerMap(fake_embed)
    m.assign(clip("alice"), SR, 0, [])
    m.open = False
    late = m.assign(clip("bob"), SR, 5, [])
    assert late.speaker is None and late.how == "no match"
    assert len(m.speakers) == 1


def test_closed_roster_poor_match_is_unknown_not_forced():
    m = SpeakerMap(fake_embed)
    m.assign(clip("alice"), SR, 0, [])
    m.assign(clip("bob"), SR, 1, [])
    m.open = False
    stranger = m.assign(clip("far"), SR, 5, [])
    assert stranger.speaker is None and stranger.label == "Speaker ?"


def test_closed_roster_weak_but_ok_match_goes_to_closest():
    m = SpeakerMap(fake_embed, match=0.9, closed_floor=0.4)
    m.assign(clip("alice"), SR, 0, [])
    m.open = False
    a = m.assign(clip("alice-ish"), SR, 5, [])
    assert a.speaker.number == 1 and a.how == "closest voice"


def test_reopen_lets_a_late_arrival_join():
    m = SpeakerMap(fake_embed)
    m.assign(clip("alice"), SR, 0, [])
    m.open = False
    m.open = True
    assert m.assign(clip("carol"), SR, 9, []).speaker.number == 2


def test_max_speakers_cap():
    m = SpeakerMap(fake_embed, max_speakers=2)
    m.assign(clip("alice"), SR, 0, [])
    m.assign(clip("bob"), SR, 1, [])
    third = m.assign(clip("carol"), SR, 2, [])
    assert third.speaker is None and len(m.speakers) == 2


def test_hand_rename_wins_over_introductions():
    m = SpeakerMap(fake_embed)
    s = m.assign(clip("alice"), SR, 0, []).speaker
    assert s.rename("Jacob Sales")  # heard during introductions
    assert s.rename("Katie", by_hand=True)  # :s1 Katie
    assert not s.rename("Someone Else")  # a later introduction cannot undo it
    assert s.label == "Katie"
    assert s.renames() == {"Speaker 1": "Katie", "Jacob Sales": "Katie"}


def test_merge_folds_labels_and_voice():
    m = SpeakerMap(fake_embed)
    a = m.assign(clip("alice"), SR, 0, [40]).speaker
    b = m.assign(clip("bob"), SR, 5, [200]).speaker
    b.rename("Jacob Sales")
    assert m.merge(2, 1) is None
    assert [s.number for s in m.speakers] == [1]
    assert a.renames() == {"Speaker 2": "Speaker 1", "Jacob Sales": "Speaker 1"}
    assert round(a.last_angle) == 200  # most recent direction kept
    # The merged voiceprint now sits between both voices.
    assert m.assign(clip("bob"), SR, 9, []).speaker is a


def test_merge_errors():
    m = SpeakerMap(fake_embed)
    m.assign(clip("alice"), SR, 0, [])
    assert m.merge(1, 1) == "Cannot merge a speaker into itself"
    assert m.merge(5, 1) == "No Speaker 5"


def test_numbers_are_not_reused_after_merge():
    m = SpeakerMap(fake_embed)
    m.assign(clip("alice"), SR, 0, [])
    m.assign(clip("bob"), SR, 1, [])
    m.merge(2, 1)
    m.open = True
    VOICES["dave"] = np.array([0.0, -1.0, 0.0])
    assert m.assign(clip("dave"), SR, 2, []).speaker.number == 3


def test_voiceprint_then_assign_voice_matches_assign():
    """The worker computes the voiceprint in parallel, then assigns: same result."""
    split, whole = SpeakerMap(fake_embed), SpeakerMap(fake_embed)
    for t, (voice, secs, angles) in enumerate(
        [("alice", 3.0, [200]), ("bob", 3.0, [90]), ("alice", 0.5, [95]), ("alice", 3.0, [])]
    ):
        samples = clip(voice, secs)
        a = split.assign_voice(split.voiceprint(samples, SR), t, angles)
        b = whole.assign(samples, SR, t, angles)
        assert (a.label, a.how) == (b.label, b.how)


def test_short_segment_has_no_voiceprint():
    calls = []
    m = SpeakerMap(lambda s, sr: calls.append(1) or fake_embed(s, sr))
    assert m.voiceprint(clip("alice", 0.5), SR) is None and not calls


def test_introduce_names_a_placeholder():
    m = SpeakerMap(fake_embed)
    a = m.introduce("Jacob", 4, [])
    assert a.speaker.number == 1 and a.label == "Jacob" and a.how == "named"
    assert a.speaker.centroid is None


def test_introduce_respects_closed_roster_and_cap():
    m = SpeakerMap(fake_embed, open=False)
    assert m.introduce("Jacob", 4, []).speaker is None and not m.speakers
    m = SpeakerMap(fake_embed, max_speakers=1)
    m.assign(clip("alice"), SR, 0, [200])
    assert m.introduce("Jacob", 4, []).speaker is None and len(m.speakers) == 1


def test_short_intro_then_long_line_is_one_speaker():
    """The 2026-11-30 bug: "This is Jacob." (short, no direction), then a long line."""
    m = SpeakerMap(fake_embed)
    m.introduce("Jacob", 4, [])
    a = m.assign(clip("alice"), SR, 7, [181])
    assert a.label == "Jacob (~181°)" and a.speaker.number == 1
    assert a.speaker.centroid is not None and len(m.speakers) == 1


def test_placeholder_adopts_same_direction_only():
    m = SpeakerMap(fake_embed)
    m.introduce("Jacob", 0, [200])
    assert m.assign(clip("alice"), SR, 30, [210]).label == "Jacob (~210°)"
    m = SpeakerMap(fake_embed)
    m.introduce("Jacob", 0, [200])
    a = m.assign(clip("alice"), SR, 1, [90])
    assert a.label == "Speaker 2 (~90°)" and m.get(1).centroid is None


def test_placeholder_without_direction_adopts_only_soon():
    m = SpeakerMap(fake_embed)
    m.introduce("Jacob", 0, [])
    assert m.assign(clip("alice"), SR, 3, []).label == "Jacob"
    m = SpeakerMap(fake_embed)
    m.introduce("Jacob", 0, [])
    assert m.assign(clip("alice"), SR, 15, []).label == "Speaker 2"


def test_known_voice_beats_placeholder():
    m = SpeakerMap(fake_embed)
    m.assign(clip("alice"), SR, 0, [200])
    m.introduce("Katie", 1, [200])  # e.g. a short intro whose direction was off
    a = m.assign(clip("alice"), SR, 2, [200])
    assert a.speaker.number == 1 and a.how == "voice"


VOICES["alice-35"] = np.array([0.35, 0.0, 0.9367])  # similarity 0.35 to alice
VOICES["alice-20"] = np.array([0.2, 0.0, 0.9798])  # similarity 0.2 to alice


def test_expected_count_keeps_room_after_introductions():
    m = SpeakerMap(fake_embed, max_speakers=2)
    m.assign(clip("alice"), SR, 0, [200])
    m.open = False  # introductions off
    assert m.room == 1
    late = m.assign(clip("bob"), SR, 60, [90])
    assert late.speaker.number == 2 and late.how == "new voice"
    assert m.assign(clip("carol"), SR, 70, [300]).speaker is None  # full
    assert m.room == 0


def test_removing_the_count_closes_the_roster_again():
    m = SpeakerMap(fake_embed, max_speakers=2)
    m.assign(clip("alice"), SR, 0, [200])
    m.open = False
    m.set_expected(0)
    assert m.max_speakers is None and m.room is None
    assert m.assign(clip("bob"), SR, 5, [90]).speaker is None


def strict_map() -> SpeakerMap:
    m = SpeakerMap(fake_embed, max_speakers=3)
    m.assign(clip("alice"), SR, 0, [200])
    m.open = False
    return m


def test_strict_new_speaker_test_outside_introductions():
    # A middling match from the same direction is not a new person (and too weak to force).
    a = strict_map().assign(clip("alice-35"), SR, 5, [200])
    assert a.speaker is None and a.how == "no match"
    # The same middling match from a new direction is.
    assert strict_map().assign(clip("alice-35"), SR, 5, [90]).speaker.number == 2
    # A clearly different voice is new from any direction (one video call, one laptop).
    assert strict_map().assign(clip("alice-20"), SR, 5, [200]).speaker.number == 2
    # No direction: only the clear difference counts.
    assert strict_map().assign(clip("alice-35"), SR, 5, []).speaker is None
    assert strict_map().assign(clip("alice-20"), SR, 5, []).speaker.number == 2


def test_introductions_on_keep_the_normal_test():
    m = SpeakerMap(fake_embed, max_speakers=3)
    m.assign(clip("alice"), SR, 0, [200])
    assert m.assign(clip("alice-35"), SR, 5, [200]).speaker.number == 2


def test_reserve_names_the_next_new_voice():
    m = SpeakerMap(fake_embed, max_speakers=2)
    m.assign(clip("alice"), SR, 0, [200])
    m.open = False
    assert m.reserve(3, "James") == "No Speaker 3. Next is Speaker 2"
    assert m.reserve(2, "James") is None
    assert m.room == 0 and m.get(2).reserved
    # Long after, from anywhere: the reserved slot fills even though the count is full.
    a = m.assign(clip("bob"), SR, 600, [90])
    assert a.label == "James (~90°)" and a.speaker.number == 2
    assert not a.speaker.reserved and a.speaker.name_locked
    assert m.assign(clip("bob"), SR, 610, [90]).how == "voice"


def test_reserve_needs_room():
    m = SpeakerMap(fake_embed)
    m.assign(clip("alice"), SR, 0, [200])
    m.open = False  # introductions off, no count
    assert m.reserve(2, "James").startswith("No room for a new speaker")
    m.open = True  # introductions on: room
    assert m.reserve(2, "James") is None
    assert m.assign(clip("bob"), SR, 5, [200]).label == "James (~200°)"


def test_merge_frees_a_slot_under_a_count():
    m = SpeakerMap(fake_embed, max_speakers=2)
    m.assign(clip("alice"), SR, 0, [200])
    m.assign(clip("bob"), SR, 1, [90])
    m.open = False
    assert m.merge(2, 1) is None and m.room == 1
    assert m.assign(clip("carol"), SR, 9, [300]).speaker.number == 3
