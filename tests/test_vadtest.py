"""Analysis tests for the VAD test, on synthetic rows. No device needed."""

from meeting_puck.vadtest import Phase, Row, phase_at, schedule, stats

QUIET = Phase("quiet", "quiet 1", 2, "")
TALK = Phase("talk", "talk B", 2, "")
QUIET2 = Phase("quiet", "quiet 2", 2, "")


def _rows(on_pattern):
    sched = schedule((QUIET, TALK, QUIET2))
    rows, on = [], []
    for i, o in enumerate(on_pattern):
        t = i * 0.1
        phase, phase_t = phase_at(sched, t)
        rows.append(Row(t, phase, phase_t, 0, o, (0, 0, 0, 0), (0, 0), -60))
        on.append(o)
    return rows, on


def test_phase_at():
    sched = schedule((QUIET, TALK))
    assert phase_at(sched, 0.5)[0] is QUIET
    assert phase_at(sched, 2.5)[0] is TALK
    assert phase_at(sched, 4.0) is None


def test_perfect_detector():
    # 0-2 s quiet off, 2-4 s talk on, 4-6 s quiet off
    rows, on = _rows([i >= 20 and i < 40 for i in range(60)])
    s = stats(rows, on)
    assert s.on_pct["talk"] == 100
    assert s.on_pct["quiet"] == 0
    assert s.hangover_s == 0


def test_hangover_and_gaps():
    # talk with one pause (off at 2.8-3.0 s), stays on 1 s into the next quiet
    pattern = [20 <= i < 28 or 30 <= i < 50 for i in range(60)]
    rows, on = _rows(pattern)
    s = stats(rows, on)
    assert s.gaps_in_talk_b == 1
    assert abs(s.hangover_s - 1.0) < 0.11
