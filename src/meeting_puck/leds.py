"""LED ring: red while recording, with the chip pointing a bright red light at the speaker.

Breathing blue while muted, dark when puck.py is not running.

Red follows the "red means recording" convention. The chip's own red light in
the middle (wired to the mute line) still means muted; we do not touch it.

The chip does the pointing: while someone talks, the ring is in the firmware's
own DoA mode. That mode turns the whole ring dark in silence, which would look
like nothing is recording, so after HOLD_S of silence we switch to ring mode
with every LED red, and back to DoA mode when speech starts. The app only picks
between those two modes; it never works out a direction itself.

On exit the colors are put back and the ring is turned off: a dark ring means
nothing is recording. `--setup` saves that dark ring to the chip's flash
(save_dark_default), so the puck is also dark after power-up.
"""

from __future__ import annotations

from meeting_puck.xvf import LED_BREATH, LED_DOA, LED_OFF, LED_RING

LED_COUNT = 12
RED_BASE = 0x60_00_00  # red ring: recording, always on
DIRECTION = 0xFF_00_00  # bright red light toward the speaker (drawn by the chip)
BLUE = 0x00_00_FF  # breathing blue: muted
BREATH_SPEED = 1  # slowest; the firmware default (8) reads as a flash
HOLD_S = 1.0  # silence before leaving DoA mode, so the ring does not flicker between words

_SAVED = ("LED_SPEED", "LED_COLOR", "LED_DOA_COLOR", "LED_RING_COLOR")


class Leds:
    def __init__(self, dev):
        self.dev = dev
        self._saved: dict[str, tuple] = {}
        self._state: str | None = None
        self._effect: int | None = None
        self._last_speech = float("-inf")

    def start(self) -> None:
        self._saved = {name: self.dev.read(name) for name in _SAVED}

    def _set_effect(self, effect: int) -> None:
        if effect != self._effect:
            self.dev.write("LED_EFFECT", effect)
            self._effect = effect

    def recording(self) -> None:
        if self._state != "recording":
            self.dev.write("LED_DOA_COLOR", RED_BASE, DIRECTION)
            self.dev.write("LED_RING_COLOR", *([RED_BASE] * LED_COUNT))
            self._last_speech = float("-inf")
            self._set_effect(LED_RING)
            self._state = "recording"

    def speech(self, speaking: bool, now: float) -> None:
        """Chip's DoA mode while someone talks; plain red after HOLD_S of silence."""
        if self._state != "recording":
            return
        if speaking:
            self._last_speech = now
            self._set_effect(LED_DOA)
        elif now - self._last_speech >= HOLD_S:
            self._set_effect(LED_RING)

    def muted(self) -> None:
        if self._state != "muted":
            self.dev.write("LED_COLOR", BLUE)
            self.dev.write("LED_SPEED", BREATH_SPEED)
            self._set_effect(LED_BREATH)
            self._state = "muted"

    def stop(self) -> None:
        """Ring off (not recording), then put the colors back."""
        self.dev.write("LED_EFFECT", LED_OFF)
        self._effect = LED_OFF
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
