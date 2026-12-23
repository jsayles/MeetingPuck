"""Vi-style command line while recording: `:` opens it, Enter runs, Esc cancels.

Recording keeps going while you type. Speaker commands all start with `s`:
  :s2 Katie      name Speaker 2 (any name, several words fine; before they
                 speak, it names the next new voice)
  :sm3 1         merge Speaker 3 into Speaker 1 (same person, split by mistake)
  :sls           list the speakers
  :sp 2          expect 2 speakers (same name as the -sp option; also :speakers)
Other commands:
  :note <text>   add a timestamped note to the transcript
  :q             stop recording
  :h             help
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ESC = "\x1b"
ENTER = ("\r", "\n")
BACKSPACE = ("\x7f", "\x08")

# One table for the keys and `:` commands. It builds both `./puck.py -h` and
# the in-session `:h`, so they cannot drift. Add new keys and commands here.
KEYS = [
    ("space", "mute / unmute (a session starts muted: press space to begin)"),
    ("i", "introductions on / off (off closes the speaker list, unless :sp leaves room)"),
    ("q", "stop (Ctrl-C also stops)"),
    (":", "open the command line (Enter runs, Esc cancels)"),
]
COMMAND_HELP = [
    (":s<N> <name>", "name speaker N, e.g. :s2 Katie (before they speak: the next new voice)"),
    (":sm<A> <B>", "merge speaker A into speaker B, e.g. :sm3 1"),
    (":sls", "list the speakers"),
    (
        ":sp <N>",
        "expect N speakers: room is kept for them after introductions "
        "(also :speakers; :sp alone shows the count, :sp 0 removes it)",
    ),
    (":note <text>", "add a timestamped note to the transcript"),
    (":q", "stop recording (also :quit, :wq, :x)"),
    (":h", "show these commands (also :help)"),
]

HELP = "   ".join(syntax for syntax, _ in COMMAND_HELP) + "   (Esc cancels)"


def table(rows: list[tuple[str, str]], indent: str = "  ") -> list[str]:
    width = max(len(k) for k, _ in rows)
    return [f"{indent}{k:<{width}}  {v}" for k, v in rows]


@dataclass
class Command:
    action: str  # "name", "merge", "speakers", "note", "list", "quit", "help", "error"
    number: int | None = None
    target: int | None = None  # merge: the speaker to merge into
    text: str = ""


def parse(line: str) -> Command:
    line = line.strip()
    if m := re.fullmatch(r"s\s*(\d+)\s+(\S.*)", line):
        return Command("name", int(m.group(1)), text=m.group(2).strip())
    if re.fullmatch(r"s\s*\d+", line):
        return Command("error", text="Give a name, e.g. :s2 Katie")
    if m := re.fullmatch(r"sm\s*(\d+)\s+(\d+)", line):
        return Command("merge", int(m.group(1)), target=int(m.group(2)))
    if re.fullmatch(r"sm\s*\d+", line):
        return Command("error", text="Say which speaker to merge into, e.g. :sm3 1")
    if m := re.fullmatch(r"note\s+(\S.*)", line):
        return Command("note", text=m.group(1).strip())
    if line == "note":
        return Command("error", text="Add the note text, e.g. :note decision: ship Friday")
    if m := re.fullmatch(r"(?:sp|speakers)(?:\s+(\d+))?", line):
        return Command("speakers", int(m.group(1)) if m.group(1) else None)
    if re.fullmatch(r"(?:sp|speakers)\s+.*", line):
        return Command("error", text="Give a number, e.g. :sp 2 (0 removes the count)")
    if line == "sls":
        return Command("list")
    if line in ("q", "quit", "wq", "x"):
        return Command("quit")
    if line in ("h", "help", ""):
        return Command("help") if line else Command("error", text="")
    return Command("error", text=f"Unknown command :{line}. {HELP}")


class CommandLine:
    def __init__(self) -> None:
        self.active = False
        self.buffer = ""

    @property
    def prompt(self) -> str:
        return ":" + self.buffer

    def open(self) -> None:
        self.active, self.buffer = True, ""

    def feed(self, keys: list[str]) -> tuple[list[str], list[str]]:
        """Feed keys while active. Returns (submitted lines, keys left over after closing)."""
        submitted: list[str] = []
        i = 0
        while i < len(keys) and self.active:
            key = keys[i]
            if key == ESC:
                if keys[i + 1 : i + 2] == ["["]:  # arrow or other escape sequence: ignore
                    i += 3
                    continue
                self.active, self.buffer = False, ""
            elif key in ENTER:
                submitted.append(self.buffer)
                self.active, self.buffer = False, ""
            elif key in BACKSPACE:
                if self.buffer:
                    self.buffer = self.buffer[:-1]
                else:
                    self.active = False  # backspace on an empty line closes it, like vi
            elif key.isprintable():
                self.buffer += key
            i += 1
        return submitted, keys[i:]
