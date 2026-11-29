from meeting_puck.seats import SeatMap, angle_diff, circular_mean


def test_circular_mean_wraps():
    assert abs(circular_mean([350, 10]) - 0) < 1e-6 or abs(circular_mean([350, 10]) - 360) < 1e-6


def test_angle_diff_wraps():
    assert angle_diff(355, 5) == 10


def test_seats_cluster_and_split():
    m = SeatMap()
    a = m.assign([40, 50])
    b = m.assign([170, 175])
    a2 = m.assign([55])
    assert a is a2 and a.name == "A"
    assert b.name == "B"
    assert m.summary() == {"A": round(a.center), "B": round(b.center)}


def test_no_readings_no_seat():
    assert SeatMap().assign([]) is None
