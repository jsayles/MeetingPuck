"""Group speech directions into seats. Direction only, not speaker identity."""

from __future__ import annotations

import math
import string
from dataclasses import dataclass

JOIN_DEGREES = 25.0  # a segment within this of a seat's center joins that seat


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


@dataclass
class Seat:
    name: str
    center: float
    count: int = 1

    @property
    def label(self) -> str:
        return f"Seat {self.name} (~{round(self.center):d}°)"

    def absorb(self, angle: float) -> None:
        # Running circular mean, weighted by how many segments the seat has.
        rad_c, rad_a = math.radians(self.center), math.radians(angle)
        x = self.count * math.cos(rad_c) + math.cos(rad_a)
        y = self.count * math.sin(rad_c) + math.sin(rad_a)
        self.center = math.degrees(math.atan2(y, x)) % 360
        self.count += 1


class SeatMap:
    def __init__(self, join_degrees: float = JOIN_DEGREES):
        self.join = join_degrees
        self.seats: list[Seat] = []

    def assign(self, angles: list[float]) -> Seat | None:
        """Assign one segment, given the DoA readings taken during its speech."""
        angle = circular_mean(angles)
        if angle is None:
            return None
        nearest = min(self.seats, key=lambda s: angle_diff(s.center, angle), default=None)
        if nearest is not None and angle_diff(nearest.center, angle) <= self.join:
            nearest.absorb(angle)
            return nearest
        seat = Seat(_name(len(self.seats)), angle)
        self.seats.append(seat)
        return seat

    def summary(self) -> dict[str, int]:
        return {s.name: round(s.center) for s in self.seats}


def _name(i: int) -> str:
    letters = string.ascii_uppercase
    return letters[i] if i < len(letters) else f"{letters[i // 26 - 1]}{letters[i % 26]}"
