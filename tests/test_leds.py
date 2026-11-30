import pytest

from meeting_puck import leds
from meeting_puck.leds import DIRECTION, RED_BASE, Leds, NotIdle, led_for, save_dark_default
from meeting_puck.xvf import LED_BREATH, LED_OFF, LED_RING


class FakeDev:
    def __init__(self):
        self.regs = {
            "LED_EFFECT": (4,),
            "LED_SPEED": (8,),
            "LED_COLOR": (0,),
            "LED_RING_COLOR": (0,) * 12,
        }
        self.writes = []

    def read(self, name):
        return self.regs[name]

    def write(self, name, *values):
        self.writes.append((name, values))
        self.regs[name] = values


def test_led_for_wraps_and_rounds():
    assert led_for(0) == leds.LED_AT_ZERO
    assert led_for(359) == led_for(0)
    assert len({led_for(a) for a in range(0, 360, 30)}) == 12


def test_ring_stays_red_when_quiet():
    dev = FakeDev()
    ring = Leds(dev)
    ring.start()
    ring.recording()
    assert dev.regs["LED_EFFECT"] == (LED_RING,)
    assert dev.regs["LED_RING_COLOR"] == (RED_BASE,) * 12

    ring.point(90, True, now=10.0)
    lit = led_for(90)
    assert dev.regs["LED_RING_COLOR"][lit] == DIRECTION
    assert dev.regs["LED_RING_COLOR"].count(RED_BASE) == 11

    n = len(dev.writes)
    ring.point(0, False, now=10.5)  # within the hold: no change, no USB write
    assert len(dev.writes) == n

    ring.point(0, False, now=11.5)  # quiet: back to all red, never dark
    assert dev.regs["LED_RING_COLOR"] == (RED_BASE,) * 12


def test_muted_breathes_slowly_and_ignores_direction():
    dev = FakeDev()
    ring = Leds(dev)
    ring.start()
    ring.muted()
    assert dev.regs["LED_EFFECT"] == (LED_BREATH,)
    assert dev.regs["LED_SPEED"] == (leds.BREATH_SPEED,)
    n = len(dev.writes)
    ring.point(90, True, now=1.0)
    assert len(dev.writes) == n


def test_stop_turns_ring_off_and_restores_colors():
    dev = FakeDev()
    before = dict(dev.regs)
    ring = Leds(dev)
    ring.start()
    ring.recording()
    ring.point(90, True, now=1.0)
    ring.muted()
    ring.stop()
    assert dev.regs == before | {"LED_EFFECT": (LED_OFF,)}


class FakeChip(FakeDev):
    def __init__(self, mute_function=1, muted=False):
        super().__init__()
        self.regs["MUTE_FUNCTION_ENABLE"] = (mute_function,)
        self.muted = muted

    def is_muted(self):
        return self.muted


def test_save_dark_default_saves_ring_off():
    dev = FakeChip()
    save_dark_default(dev)
    assert dev.writes == [("LED_EFFECT", (LED_OFF,)), ("SAVE_CONFIGURATION", (1,))]


@pytest.mark.parametrize("chip", [FakeChip(mute_function=0), FakeChip(muted=True)])
def test_save_dark_default_refuses_mid_session(chip):
    with pytest.raises(NotIdle):
        save_dark_default(chip)
    assert chip.writes == []
