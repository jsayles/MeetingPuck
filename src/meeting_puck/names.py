"""Pick speakers' names out of what they say, and fix spellings from a list.

While introductions mode is on, a remark like "I'm Jacob", "my name is Jacob
Sayles", "this is Jacob" or just "Jacob Sayles." names the voice that said it. The
introduction must open the remark or a sentence (after at most a greeting), so a
mention like "one of the leads is Maria Chen" does not count.
Parakeet writes names capitalized, so the name must start with a capital letter;
that keeps "I'm sorry" and "this is great" out. A short blocklist handles
capitalized words that are not names.

names.txt (one name per line, next to puck.py, not in git) fixes spellings: a
heard name close to a listed name becomes the listed one ("Jacob Sales" becomes
"Jacob Sayles"). A first name alone matches a listed full name.
"""

from __future__ import annotations

import difflib
import os
import re
from pathlib import Path

NAMES_FILE = Path(os.environ.get("PUCK_NAMES", Path(__file__).resolve().parents[2] / "names.txt"))

_NAME = r"([A-Z][\w'-]*(?: [A-Z][\w'-]*){0,2})"
# An introduction opens a remark or a sentence, after at most a greeting or filler:
# "Okay. This is Jacob", "Hi, I'm Maria", but not "one of the leads is Maria Chen".
_LEAD = r"(?:^|[.!?] +)(?i:(?:hi|hello|hey|okay|ok|so|yeah|yes|um|uh|oh|well|and)\b[,.!]? *)*"
_PATTERNS = [
    re.compile(_LEAD + r"(?i:my name is|my name's|i'm|i am|this is|call me) " + _NAME),
    re.compile(r"^(?i:hi|hello|hey)?[,!. ]*" + _NAME + r"[.!]?$"),  # the whole remark is a name
]

_NOT_NAME_WORDS = """
    Okay OK Ok Yes Yeah No Sorry Sure Fine Good Great Glad Happy Here There Back Done
    Ready Still Also Just So Not Going Thanks Thank Right Well Hi Hello Hey Bye Cool
    Nice Perfect Excellent Alright Anyway Actually Basically Mm Hmm Uh Um Oh Wow It
    I The A An And But This That Speaker Everyone Everybody Nobody Someone Me Myself
    Monday Tuesday Wednesday Thursday Friday Saturday Sunday Today Tomorrow Yesterday
    January February March April May June July August September October November December
    Morning Afternoon Evening Tonight Noon Midnight Now Later Soon Never Always Maybe
    Absolutely Definitely Exactly Totally Probably Correct True Agreed Awesome Interesting
    Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen
    Fifteen Sixteen Seventeen Eighteen Nineteen Twenty Thirty Forty Fifty Sixty Half Quarter
    Starting Getting Looking Trying Working Thinking Coming
    """
# Contractions are never names: "I'm I'm around" is a stammer, not "I'm" introducing "I'm".
_CONTRACTION = re.compile(r"'(?:m|re|ve|ll|d)$|n't$", re.IGNORECASE)
_NOT_NAMES = {w.lower() for w in _NOT_NAME_WORDS.split()}


def extract_name(text: str) -> str | None:
    """The name someone introduces themselves with, or None."""
    text = text.strip()
    for pattern in _PATTERNS:
        m = pattern.search(text)
        if not m:
            continue
        name = m.group(1)
        # "This is Jacob's laptop" is not an introduction.
        first = name.split()[0]
        if (
            len(first) < 2
            or first.lower() in _NOT_NAMES
            or _CONTRACTION.search(first)
            or re.search(r"'s\b", name)
        ):
            continue
        return name
    return None


class KnownNames:
    def __init__(self, names: list[str]):
        self.names = [n.strip() for n in names if n.strip() and not n.lstrip().startswith("#")]

    @classmethod
    def load(cls, path: Path = NAMES_FILE) -> KnownNames:
        if not path.exists():
            return cls([])
        return cls(path.read_text(encoding="utf-8").splitlines())

    def snap(self, heard: str) -> str:
        """The listed spelling of a heard name, or the name as heard."""
        if not self.names:
            return heard
        lower = {n.lower(): n for n in self.names}
        match = difflib.get_close_matches(heard.lower(), list(lower), n=1, cutoff=0.75)
        if match:
            return lower[match[0]]
        if " " not in heard:  # a first name alone
            firsts = {n.split()[0].lower(): n for n in self.names}
            match = difflib.get_close_matches(heard.lower(), list(firsts), n=1, cutoff=0.8)
            if match:
                return firsts[match[0]]
        return heard
