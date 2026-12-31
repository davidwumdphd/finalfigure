"""Colors for a number: its place in the range, held to the range, picks a color between
the listed ones.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from finalfigure.geom import RGB
from finalfigure.scales.continuous import ContinuousScale
from finalfigure.theme import hex_rgb


@dataclass(frozen=True, slots=True)
class SequentialColorScale:
    domain: tuple[float, float]
    stops: tuple[RGB, ...]

    @classmethod
    def from_hex(cls, domain: tuple[float, float],
                 hexes: Sequence[str]) -> "SequentialColorScale":
        return cls(domain=(float(domain[0]), float(domain[1])),
                   stops=tuple(hex_rgb(h) for h in hexes))

    def __call__(self, value: float) -> RGB:
        t = ContinuousScale(domain=self.domain, range=(0.0, 1.0))(value)
        t = 0.0 if t < 0.0 else 1.0 if t > 1.0 else t
        n = len(self.stops) - 1
        scaled = t * n
        i = int(scaled)
        if i >= n:
            return self.stops[n]
        f = scaled - i
        a, b = self.stops[i], self.stops[i + 1]
        return RGB(a.r + (b.r - a.r) * f,
                   a.g + (b.g - a.g) * f,
                   a.b + (b.b - a.b) * f)
