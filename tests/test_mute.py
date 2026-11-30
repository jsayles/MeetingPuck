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
    m.start(muted=False)
    assert puck.function == 0 and not m.muted
    m.toggle()
    m.stop()
    assert puck.function == 1 and puck.mute_line == 0


def test_space_and_button_share_state():
    puck, clock = FakePuck(), Clock()
    m = MuteController(puck, clock)
    m.start(muted=False)
    assert m.toggle() is True  # space bar
    clock.t += 1
    puck.pending = 1  # button press
    assert m.poll_button() and not m.muted
    assert puck.mute_line == 0


def test_one_press_seen_twice_toggles_once():
    puck, clock = FakePuck(), Clock()
    m = MuteController(puck, clock)
    m.start(muted=False)
    puck.pending, puck.button = 1, True  # event and live pin in the same poll
    assert m.poll_button() and m.muted
    clock.t += 0.05
    puck.button = False
    assert not m.poll_button()
    assert m.muted


class LaggyPuck(FakePuck):
    """Like the real chip: for about 15 ms after a write, reads return the old value."""

    def __init__(self, clock):
        super().__init__()
        self.clock = clock
        self.old, self.written_at = 0, -1e9

    def set_muted(self, muted):
        self.old, self.mute_line, self.written_at = self.mute_line, int(muted), self.clock()

    def is_muted(self):
        fresh = self.clock() - self.written_at >= 0.015
        return bool(self.mute_line if fresh else self.old)


def test_stale_read_back_does_not_flip_state():
    clock = Clock()
    puck = LaggyPuck(clock)
    m = MuteController(puck, clock)
    m.start(muted=False)
    clock.t += 1
    assert m.toggle() is True  # space: mute
    clock.t += 5
    assert m.toggle() is False  # space: unmute
    assert puck.is_muted()  # chip still reports the old value
    clock.t += 0.05
    assert m.refresh() is False  # inside the settle window: not re-read
    clock.t += 1
    assert m.refresh() is False  # after settling the chip agrees


def test_session_starts_muted_by_default():
    puck = FakePuck()
    m = MuteController(puck)
    m.start()
    assert m.muted and puck.mute_line == 1
    m.stop()
    assert puck.mute_line == 0 and puck.function == 1
