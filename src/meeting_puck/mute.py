"""Mute, owned by the app while it runs.

The built-in button action is switched off at start, so the firmware never
toggles mute behind our back (that put the two out of sync in an early test).
Every input (space bar, the hardware button, later a BLE table button) calls
toggle(), which sets the real hardware mute line (GPO X0D30). On exit the
built-in action is restored.
"""

from __future__ import annotations

import time

from meeting_puck.xvf import GPI_BUTTON_INDEX

BUTTON_BIT = 1 << GPI_BUTTON_INDEX
DEBOUNCE_S = 0.4
SETTLE_S = 0.2  # the chip applies a mute write within about 15 ms


class MuteController:
    def __init__(self, dev, clock=time.monotonic):
        self.dev = dev
        self.clock = clock
        self._saved_function: int | None = None
        self._last_toggle = -1e9
        self._last_set = -1e9
        self._button_was_down = False
        self.muted = False

    def start(self, muted: bool = True) -> None:
        """Take over the button. Sessions start muted: nothing is recorded by surprise."""
        self._saved_function = int(self.dev.read("MUTE_FUNCTION_ENABLE")[0])
        self.dev.write("MUTE_FUNCTION_ENABLE", 0)
        self.dev.read("GPI_EVENT_PENDING_ALL")  # clear stale presses
        self.set(muted)

    def stop(self) -> None:
        self.set(False)
        if self._saved_function is not None:
            self.dev.write("MUTE_FUNCTION_ENABLE", self._saved_function)

    def set(self, muted: bool) -> None:
        # Trust what we wrote. Measured 2026-11-29: an immediate read-back
        # returned the old value 20/20 times and settled within 1 to 15 ms.
        self.dev.set_muted(muted)
        self.muted = muted
        self._last_set = self.clock()

    def toggle(self) -> bool:
        self._last_toggle = self.clock()
        self.set(not self.muted)
        return self.muted

    def poll_button(self) -> bool:
        """Check the hardware button. Returns True if it toggled mute.

        Uses the firmware's latched press event and, as a backup, a falling edge
        on the live pin. Both can report the same press, so presses closer than
        DEBOUNCE_S to the last toggle are ignored.
        """
        pending = int(self.dev.read("GPI_EVENT_PENDING_ALL")[0]) & BUTTON_BIT
        down = self.dev.button_down()
        pressed = bool(pending) or (down and not self._button_was_down)
        self._button_was_down = down
        if pressed and self.clock() - self._last_toggle >= DEBOUNCE_S:
            self.toggle()
            return True
        return False

    def refresh(self) -> bool:
        """Re-read the mute line (the truth) in case something else changed it.

        Skipped right after our own write, while the chip is still applying it.
        """
        if self.clock() - self._last_set >= SETTLE_S:
            self.muted = self.dev.is_muted()
        return self.muted
