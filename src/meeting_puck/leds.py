"""LED ring: green with a direction arc while recording, red while muted.

Recording uses the firmware's own DoA mode, so the chip points the ring at the
speaker by itself. The original LED settings are restored on exit.
"""

from __future__ import annotations

from meeting_puck.xvf import LED_DOA, LED_SINGLE

GREEN_BASE = 0x00_30_00  # dim green ring
DIRECTION = 0xFF_FF_FF  # bright arc toward the speaker
RED = 0xFF_00_00

_SAVED = ("LED_EFFECT", "LED_COLOR", "LED_DOA_COLOR")


class Leds:
    def __init__(self, dev):
        self.dev = dev
        self._saved: dict[str, tuple] = {}
        self._state: str | None = None

    def start(self) -> None:
        self._saved = {name: self.dev.read(name) for name in _SAVED}

    def recording(self) -> None:
        if self._state != "recording":
            self.dev.write("LED_DOA_COLOR", GREEN_BASE, DIRECTION)
            self.dev.write("LED_EFFECT", LED_DOA)
            self._state = "recording"

    def muted(self) -> None:
        if self._state != "muted":
            self.dev.write("LED_COLOR", RED)
            self.dev.write("LED_EFFECT", LED_SINGLE)
            self._state = "muted"

    def stop(self) -> None:
        # Colors first, then the effect, so the ring never flashes a wrong color.
        for name in ("LED_COLOR", "LED_DOA_COLOR", "LED_EFFECT"):
            if name in self._saved:
                self.dev.write(name, *self._saved[name])
