"""A linear scale: normalize over the domain, then interpolate over the range.

A domain of zero width maps to the middle of the range. A reversed range (y grows
down the page) is plain arithmetic.
"""

from dataclasses import dataclass, replace

from finalfigure.scales.ticks import nice as _nice
from finalfigure.scales.ticks import ticks as _ticks


@dataclass(frozen=True, slots=True)
class ContinuousScale:
    domain: tuple[float, float] = (0.0, 1.0)
    range: tuple[float, float] = (0.0, 1.0)

    def __call__(self, x: float) -> float:
        d0, d1 = self.domain
        r0, r1 = self.range
        t = 0.5 if d1 == d0 else (x - d0) / (d1 - d0)
        return r0 + t * (r1 - r0)

    def with_range(self, range_: tuple[float, float]) -> "ContinuousScale":
        return replace(self, range=range_)

    def ticks(self, count: float = 10) -> list[float]:
        return _ticks(self.domain[0], self.domain[1], count)

    def nice(self, count: float = 10) -> "ContinuousScale":
        lo, hi = _nice(self.domain[0], self.domain[1], count)
        return replace(self, domain=(lo, hi))
