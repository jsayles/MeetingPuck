"""LED ring: red with a bright red LED toward the speaker while recording, blue breath when muted.

Red follows the "red means recording" convention. The chip's own red light in
the middle (wired to the mute line) still means muted; we do not touch it.

The firmware's DoA mode turns its whole ring off when nobody is talking, so a
quiet room would look like nothing is recording. Instead we use ring mode (one
color per LED) and draw the direction ourselves from the DoA angle the session
already reads. On exit the colors are put back and the ring is turned off: a
dark ring means nothing is recording. `--setup` saves that dark ring to the
chip's flash (save_dark_default), so the puck is also dark after power-up.
"""

from __future__ import annotations

from meeting_puck.xvf import LED_BREATH, LED_OFF, LED_RING

LED_COUNT = 12
RED_BASE = 0x60_00_00  # red ring: recording, always on
DIRECTION = 0xFF_00_00  # bright red LED toward the speaker
BLUE = 0x00_00_FF  # breathing blue: muted
BREATH_SPEED = 1  # slowest; the firmware default (8) reads as a flash
HOLD_S = 1.0  # keep pointing this long after speech stops, so the LED does not flicker

# Which LED faces DoA angle 0, and whether LED numbers run with the angle (+1) or against it (-1).
LED_AT_ZERO = 0
LED_STEP = 1

_SAVED = ("LED_SPEED", "LED_COLOR", "LED_RING_COLOR")


def led_for(angle: float) -> int:
    """The LED facing a DoA angle in degrees."""
    slot = round(angle / (360 / LED_COUNT)) % LED_COUNT
    return (LED_AT_ZERO + LED_STEP * slot) % LED_COUNT


def ring_colors(lit: int | None) -> list[int]:
    colors = [RED_BASE] * LED_COUNT
    if lit is not None:
        colors[lit] = DIRECTION
    return colors


class Leds:
    def __init__(self, dev):
        self.dev = dev
        self._saved: dict[str, tuple] = {}
        self._state: str | None = None
        self._lit: int | None = None
        self._last_speech = float("-inf")

    def start(self) -> None:
        self._saved = {name: self.dev.read(name) for name in _SAVED}

    def recording(self) -> None:
        if self._state != "recording":
            self._lit = None
            self.dev.write("LED_RING_COLOR", *ring_colors(None))
            self.dev.write("LED_EFFECT", LED_RING)
            self._state = "recording"

    def point(self, angle: float, speech: bool, now: float) -> None:
        """Light the LED toward the speaker; plain red once the room has been quiet for HOLD_S."""
        if self._state != "recording":
            return
        if speech:
            self._last_speech = now
            lit = led_for(angle)
        elif now - self._last_speech < HOLD_S:
            lit = self._lit
        else:
            lit = None
        if lit != self._lit:
            self.dev.write("LED_RING_COLOR", *ring_colors(lit))
            self._lit = lit

    def muted(self) -> None:
        if self._state != "muted":
            self.dev.write("LED_COLOR", BLUE)
            self.dev.write("LED_SPEED", BREATH_SPEED)
            self.dev.write("LED_EFFECT", LED_BREATH)
            self._state = "muted"

    def stop(self) -> None:
        """Ring off (not recording), then put the colors back."""
        self.dev.write("LED_EFFECT", LED_OFF)
        for name, values in self._saved.items():
            self.dev.write(name, *values)


class NotIdle(RuntimeError):
    pass


def save_dark_default(dev) -> None:
    """Save a dark ring to the chip's flash, so the puck is dark whenever puck.py is not running.

    SAVE_CONFIGURATION saves every current setting, so first check the chip is in
    its normal state (not left over from a session or a crash). Undo with
    CLEAR_CONFIGURATION 1.
    """
    if dev.read("MUTE_FUNCTION_ENABLE")[0] != 1 or dev.is_muted():
        raise NotIdle(
            "the puck looks mid-session (button mute off or mics muted). "
            "Stop puck.py, or unplug and replug the puck, then run --setup again."
        )
    dev.write("LED_EFFECT", LED_OFF)
    dev.write("SAVE_CONFIGURATION", 1)
