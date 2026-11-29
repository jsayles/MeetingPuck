"""Single-key input from the terminal without waiting for Enter."""

from __future__ import annotations

import os
import select
import sys
import termios
import tty


class Keys:
    """Use as a context manager. Ctrl-C still works (cbreak keeps signals)."""

    def __init__(self, stream=sys.stdin):
        self.stream = stream
        self.enabled = stream.isatty()
        self._saved = None

    def __enter__(self) -> Keys:
        if self.enabled:
            fd = self.stream.fileno()
            self._saved = termios.tcgetattr(fd)
            tty.setcbreak(fd)
        return self

    def __exit__(self, *exc) -> None:
        if self._saved is not None:
            termios.tcsetattr(self.stream.fileno(), termios.TCSADRAIN, self._saved)

    def read(self) -> list[str]:
        """Return keys pressed since the last call. Never blocks."""
        # Read the raw fd: sys.stdin's own buffer could hide keys from select().
        keys: list[str] = []
        if not self.enabled:
            return keys
        fd = self.stream.fileno()
        while select.select([fd], [], [], 0)[0]:
            data = os.read(fd, 64)
            if not data:
                break
            keys.extend(data.decode(errors="ignore"))
        return keys
