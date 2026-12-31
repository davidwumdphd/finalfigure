"""The axis range that leaves room for every mark at its size in points.

Closed form, after plotly.js getAutoRange: of all pairs of extremes, take the one that
needs the most data units per point, then widen it by its own padding.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Extreme:
    """A data value, and the points its mark reaches past it."""

    val: float
    pad_pt: float


def _outermost(extremes: list[Extreme], *, low: bool) -> list[Extreme]:
    """The first outermost extreme for each distinct pad. The rest can never win:
    at equal padding, a wider data span always gives the larger slope."""
    best: dict[float, Extreme] = {}
    for e in extremes:
        kept = best.get(e.pad_pt)
        if kept is None or (e.val < kept.val if low else e.val > kept.val):
            # Reinsert at the end: autorange breaks ties by input order.
            best.pop(e.pad_pt, None)
            best[e.pad_pt] = e
    return list(best.values())


def autorange(extremes: list[Extreme], panel_len_pt: float) -> tuple[float, float]:
    """The (low, high) range in data units for a linear axis ``panel_len_pt`` long."""
    low, high = min(e.val for e in extremes), max(e.val for e in extremes)
    # Values that differ only by rounding, such as averages of one number, count as equal.
    if high - low <= 3e-15 * max(abs(low), abs(high)):
        return (low - 1.0, low + 1.0)

    best = 0.0
    domain = (low, high)
    for lo in _outermost(extremes, low=True):
        for hi in _outermost(extremes, low=False):
            span = hi.val - lo.val
            room = panel_len_pt - lo.pad_pt - hi.pad_pt
            # Padding may not squeeze the data below a tenth of the panel.
            padded = room > panel_len_pt / 10.0
            slope = span / (room if padded else panel_len_pt)
            if span > 0 and slope > best:
                best = slope
                domain = (
                    (lo.val - slope * lo.pad_pt, hi.val + slope * hi.pad_pt)
                    if padded else (lo.val, hi.val)
                )
    return domain
