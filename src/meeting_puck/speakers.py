"""Label speakers by voice, with direction as the fallback.

Each segment long enough for a reliable voiceprint (TitaNet embedding) is
compared with every known speaker's average voiceprint. Close enough: same
speaker. Otherwise: a new speaker. So someone who moves around the table keeps
their label. Short segments fall back to direction: the most recent speaker
heard from about the same angle.

Calibration (2026-11-29, TitaNet large, one real speaker plus four sample clips):
the same voice from opposite sides of the puck scored 0.59 to 0.65, other voices
scored at most 0.14 against it. A 1.3 s segment matched poorly with everything.
A threshold of 0.35 merged two different sample voices (0.45), so MATCH is 0.5.
MATCH and MIN_VOICE_S are first guesses until a real multi-person recording.

The roster is open while introductions are on: a voice that matches nobody
becomes a new speaker. Once introductions end the roster is closed: no new
speakers are guessed, a good match goes to the closest person, and a poor match
(below CLOSED_FLOOR) is "Speaker ?" so a stranger's words are never pinned on
someone at the table. A next-room voice in an open-roster test (2026-11-29)
matched itself at only 0.25 to 0.41, which made six speakers out of one reader.

A short introduction ("This is Jacob.", under MIN_VOICE_S) has no voiceprint, so
it cannot be matched by voice. If it also matches nobody by direction, introduce()
makes a named placeholder: a speaker with no voiceprint yet. The next new voice
from the same direction (or, when either direction is unknown, within ADOPT_S
seconds) becomes that placeholder instead of a new speaker. Known risk: if the
introduction had no direction and someone else speaks next, within ADOPT_S, that
person gets the name. :sN and :sm fix it.

An expected speaker count (-sp N or :sp N) keeps room on the list apart from
introductions: the roster stays open until N speakers exist, even with
introductions off. Outside introductions a new speaker needs stronger evidence,
so a regular's off-day voice does not take the open slot: a voice match below
NEW_FLOOR whatever the direction (several people on one video call share the
laptop's direction), or below MATCH from a direction no known speaker was last
heard from. NEW_FLOOR is a first guess: the same voice scored as low as 0.25 to
0.41 from the next room, other voices at most 0.14 (2026-11-29).

:sN before speaker N has spoken reserves a hand-named slot. It waits with no
time or direction limit, and the first voice that passes the new-speaker test
fills it.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

MATCH = 0.5  # cosine similarity to a speaker's average voiceprint
CLOSED_FLOOR = 0.4  # roster closed: below this, "Speaker ?" rather than a forced match
NEW_FLOOR = 0.3  # introductions off: below this, a new speaker from any direction (first guess)
MIN_VOICE_S = 1.5  # shorter segments use direction instead
NEAR_DEGREES = 35.0
ADOPT_S = 10.0  # no direction: a placeholder takes a new voice heard this soon (first guess)


def circular_mean(angles: list[float]) -> float | None:
    if not angles:
        return None
    x = sum(math.cos(math.radians(a)) for a in angles)
    y = sum(math.sin(math.radians(a)) for a in angles)
    if math.hypot(x, y) < 1e-9:
        return None
    return math.degrees(math.atan2(y, x)) % 360


def angle_diff(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


class VoiceEmbedder:
    """TitaNet speaker embeddings via sherpa-onnx. Returns unit vectors."""

    def __init__(self, model_path: Path, num_threads: int = 4):
        import sherpa_onnx

        cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(model_path), num_threads=num_threads
        )
        self._ex = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)

    def __call__(self, samples: np.ndarray, sample_rate: int) -> np.ndarray:
        stream = self._ex.create_stream()
        stream.accept_waveform(sample_rate, np.ascontiguousarray(samples, np.float32))
        stream.input_finished()
        v = np.array(self._ex.compute(stream), np.float32)
        return v / (np.linalg.norm(v) + 1e-9)


@dataclass
class Speaker:
    number: int
    name: str | None = None  # learned during introductions or set with :sN
    name_locked: bool = False  # set by hand: introductions will not change it
    reserved: bool = False  # named with :sN before speaking: waits for their first voice
    former_labels: list[str] = field(default_factory=list)  # labels used in earlier lines
    centroid: np.ndarray | None = None  # unit vector, None until heard long enough
    voice_count: int = 0
    last_angle: float | None = None
    last_t: float = -math.inf

    @property
    def label(self) -> str:
        return self.name or self.default_label

    @property
    def default_label(self) -> str:
        return f"Speaker {self.number}"

    def rename(self, name: str, by_hand: bool = False) -> bool:
        """Give this speaker a name. Returns False if a hand-set name blocks it."""
        if self.name_locked and not by_hand:
            return False
        if self.label != name and self.label not in self.former_labels:
            self.former_labels.append(self.label)
        self.name = name
        self.name_locked = self.name_locked or by_hand
        return True

    def renames(self) -> dict[str, str]:
        """Earlier labels of this speaker mapped to the final one."""
        return {old: self.label for old in self.former_labels if old != self.label}

    def add_voice(self, v: np.ndarray) -> None:
        total = v if self.centroid is None else self.centroid * self.voice_count + v
        self.centroid = total / (np.linalg.norm(total) + 1e-9)
        self.voice_count += 1


@dataclass
class Assignment:
    speaker: Speaker | None
    angle: float | None
    how: str  # "voice", "new voice", "direction", "unknown"
    similarity: float | None = None

    @property
    def label(self) -> str:
        name = self.speaker.label if self.speaker else "Speaker ?"
        return f"{name} (~{round(self.angle):d}°)" if self.angle is not None else name

    @property
    def detail(self) -> str:
        sim = f" {self.similarity:.2f}" if self.similarity is not None else ""
        return f"{self.how}{sim}"


@dataclass
class SpeakerMap:
    embed: Callable[[np.ndarray, int], np.ndarray]
    match: float = MATCH
    min_voice_s: float = MIN_VOICE_S
    near_degrees: float = NEAR_DEGREES
    closed_floor: float = CLOSED_FLOOR
    new_floor: float = NEW_FLOOR
    adopt_s: float = ADOPT_S
    # Expected count (-sp, :sp): at most this many, and room is kept for them
    # after introductions end. None: introductions alone open and close the roster.
    max_speakers: int | None = None
    open: bool = True  # introductions are on: new voices become new speakers, freely
    speakers: list[Speaker] = field(default_factory=list)
    # Numbers are never reused: a merged-away "Speaker 3" must not come back as
    # a different person, or the relabel at close would move their lines.
    _next_number: int = 1
    # assign() runs on the transcription worker, merge() on the main loop.
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def get(self, number: int) -> Speaker | None:
        return next((s for s in self.speakers if s.number == number), None)

    def merge(self, src_number: int, dst_number: int) -> str | None:
        """Fold speaker src into dst (:sm3 1). Returns an error message or None."""
        with self._lock:
            src, dst = self.get(src_number), self.get(dst_number)
            if src is None or dst is None:
                missing = src_number if src is None else dst_number
                return f"No Speaker {missing}"
            if src is dst:
                return "Cannot merge a speaker into itself"
            if src.centroid is not None:
                if dst.centroid is None:
                    dst.centroid, dst.voice_count = src.centroid, src.voice_count
                else:
                    total = dst.centroid * dst.voice_count + src.centroid * src.voice_count
                    dst.centroid = total / (np.linalg.norm(total) + 1e-9)
                    dst.voice_count += src.voice_count
            for label in [*src.former_labels, src.label]:
                if label != dst.label and label not in dst.former_labels:
                    dst.former_labels.append(label)
            if src.last_t > dst.last_t:
                dst.last_t, dst.last_angle = src.last_t, src.last_angle
            self.speakers.remove(src)
            return None

    @property
    def accepting(self) -> bool:
        """There is room for a new speaker."""
        if self.max_speakers is not None:
            return len(self.speakers) < self.max_speakers
        return self.open

    @property
    def room(self) -> int | None:
        """Free slots under the expected count, or None without a count."""
        if self.max_speakers is None:
            return None
        return max(0, self.max_speakers - len(self.speakers))

    def set_expected(self, n: int) -> None:
        """:sp N. 0 removes the count. Fewer than there are only closes the roster."""
        with self._lock:
            self.max_speakers = n or None

    def reserve(self, number: int, name: str) -> str | None:
        """:sN for a speaker who has not spoken yet. Returns an error message or None."""
        with self._lock:
            if self.get(number) is not None:
                return None
            if number != self._next_number:
                return f"No Speaker {number}. Next is Speaker {self._next_number}"
            if not self.accepting:
                return "No room for a new speaker: :sp N sets how many, or press i"
            self.speakers.append(Speaker(number, name=name, name_locked=True, reserved=True))
            self._next_number += 1
            return None

    def assign(
        self, samples: np.ndarray, sample_rate: int, t: float, angles: list[float]
    ) -> Assignment:
        return self.assign_voice(self.voiceprint(samples, sample_rate), t, angles)

    def voiceprint(self, samples: np.ndarray, sample_rate: int) -> np.ndarray | None:
        """The segment's voiceprint, or None if it is too short to trust.

        Touches no speaker state, so it can run in parallel with transcription.
        """
        if len(samples) / sample_rate < self.min_voice_s:
            return None
        return self.embed(samples, sample_rate)

    def assign_voice(self, voice: np.ndarray | None, t: float, angles: list[float]) -> Assignment:
        """Label a segment from its voiceprint (see voiceprint()) and directions."""
        with self._lock:
            return self._assign(voice, t, circular_mean(angles))

    def introduce(self, name: str, t: float, angles: list[float]) -> Assignment:
        """A named speaker from a remark too short for a voiceprint (see module doc)."""
        angle = circular_mean(angles)
        with self._lock:
            if not self.accepting:
                return Assignment(None, angle, "unknown")
            speaker = Speaker(self._next_number, name=name, last_angle=angle, last_t=t)
            self._next_number += 1
            self.speakers.append(speaker)
            return Assignment(speaker, angle, "named")

    def _assign(self, voice: np.ndarray | None, t: float, angle: float | None) -> Assignment:
        result = self._by_voice(voice, angle, t) if voice is not None else self._by_direction(angle)
        if result.speaker is not None:
            result.speaker.last_t = t
            if angle is not None:
                result.speaker.last_angle = angle
        return result

    def _placeholder(self, angle: float | None, t: float) -> Speaker | None:
        """The most recent named speaker with no voiceprint that this voice could be."""

        def fits(s: Speaker) -> bool:
            if angle is not None and s.last_angle is not None:
                return angle_diff(s.last_angle, angle) <= self.near_degrees
            return t - s.last_t <= self.adopt_s

        waiting = [s for s in self.speakers if s.centroid is None]
        heard = [s for s in waiting if not s.reserved and fits(s)]
        if heard:
            return max(heard, key=lambda s: s.last_t)
        reserved = [s for s in waiting if s.reserved]
        return min(reserved, key=lambda s: s.number) if reserved else None

    def _is_new(self, best: float | None, angle: float | None) -> bool:
        """Is a voice that matched nobody well a new person? Stricter outside introductions."""
        if best is None:
            return True
        if self.open:
            return best < self.match
        if best < self.new_floor:
            return True
        if best >= self.match or angle is None:
            return False
        heard = [s for s in self.speakers if s.centroid is not None]
        return all(
            s.last_angle is not None and angle_diff(s.last_angle, angle) > self.near_degrees
            for s in heard
        )

    def _by_voice(self, v: np.ndarray, angle: float | None, t: float) -> Assignment:
        known = [s for s in self.speakers if s.centroid is not None]
        best, nearest = None, None
        if known:
            sims = [float(v @ s.centroid) for s in known]
            i = int(np.argmax(sims))
            best, nearest = sims[i], known[i]
            if best >= self.match:
                nearest.add_voice(v)
                return Assignment(nearest, angle, "voice", best)
        if self._is_new(best, angle):
            # A placeholder is already on the list, so it fills even when the count is full.
            if (waiting := self._placeholder(angle, t)) is not None:
                waiting.add_voice(v)
                waiting.reserved = False
                return Assignment(waiting, angle, "new voice", best)
            if self.accepting:
                speaker = Speaker(self._next_number)
                self._next_number += 1
                speaker.add_voice(v)
                self.speakers.append(speaker)
                return Assignment(speaker, angle, "new voice", best)
        # No room, or not convincingly new: closest person if close enough, never a
        # new speaker. Not added to their voiceprint: a weaker match should not pull it.
        if nearest is not None and best >= self.closed_floor:
            return Assignment(nearest, angle, "closest voice", best)
        return Assignment(None, angle, "no match", best)

    def _by_direction(self, angle: float | None) -> Assignment:
        if angle is not None:
            near = [
                s
                for s in self.speakers
                if s.last_angle is not None and angle_diff(s.last_angle, angle) <= self.near_degrees
            ]
            if near:
                return Assignment(max(near, key=lambda s: s.last_t), angle, "direction")
        return Assignment(None, angle, "unknown")
