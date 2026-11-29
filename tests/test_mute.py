from meeting_puck.mute import MuteController


class FakePuck:
    def __init__(self):
        self.mute_line = 0
        self.function = 1
        self.pending = 0
        self.button = False

    def read(self, name):
        if name == "MUTE_FUNCTION_ENABLE":
            return (self.function,)
        if name == "GPI_EVENT_PENDING_ALL":
            p, self.pending = self.pending, 0
            return (p,)
        raise KeyError(name)

    def write(self, name, *values):
        assert name == "MUTE_FUNCTION_ENABLE"
        self.function = values[0]

    def set_muted(self, muted):
        self.mute_line = int(muted)

    def is_muted(self):
        return bool(self.mute_line)

    def button_down(self):
        return self.button


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def test_start_takes_over_and_stop_restores():
    puck = FakePuck()
    m = MuteController(puck)
    m.start()
    assert puck.function == 0 and not m.muted
    m.toggle()
    m.stop()
    assert puck.function == 1 and puck.mute_line == 0


def test_space_and_button_share_state():
    puck, clock = FakePuck(), Clock()
    m = MuteController(puck, clock)
    m.start()
    assert m.toggle() is True  # space bar
    clock.t += 1
    puck.pending = 1  # button press
    assert m.poll_button() and not m.muted
    assert puck.mute_line == 0


def test_one_press_seen_twice_toggles_once():
    puck, clock = FakePuck(), Clock()
    m = MuteController(puck, clock)
    m.start()
    puck.pending, puck.button = 1, True  # event and live pin in the same poll
    assert m.poll_button() and m.muted
    clock.t += 0.05
    puck.button = False
    assert not m.poll_button()
    assert m.muted
