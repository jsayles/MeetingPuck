from meeting_puck.session import status_line


def line(**kw):
    args = dict(started=True, muted=False, intro=False, t=291, paused_s=0, speech=False, angle=0)
    args.update(kw)
    return status_line(**args)


def test_states():
    assert line(started=False, muted=True, t=0).startswith("MUTED   00:00:00  press space")
    assert line(intro=True, speech=True, angle=233).startswith("INTRO   00:04:51  speech 233°")
    assert line().startswith("RECORD  00:04:51  quiet")
    assert line(muted=True, intro=True, paused_s=11).startswith("MUTED   00:04:51  paused 11s")


def test_timestamp_and_detail_never_move():
    lines = [
        line(started=False, muted=True),
        line(intro=True, speech=True, angle=5),
        line(speech=True, angle=233),
        line(),
        line(muted=True, paused_s=3),
    ]
    assert {ln.index("00:") for ln in lines} == {8}
    assert {ln.index("00:") + 10 for ln in lines} == {18}  # detail column
    speech, quiet = line(speech=True, angle=233), line()
    assert len(speech) == len(quiet)  # speech <-> quiet does not change the width
