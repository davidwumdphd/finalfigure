"""Turn a figure's position scales into functions from data to page positions."""

import math
import unicodedata
from collections.abc import Callable

from finalfigure.geom import Rect
from finalfigure.scales.band import BandScale as RuntimeBandScale
from finalfigure.scales.calendar import day_number
from finalfigure.scales.continuous import ContinuousScale
from finalfigure.spec.nodes import BandScale as BandScaleSpec
from finalfigure.spec.nodes import Figure, LinearScale, TemporalScale as TemporalScaleSpec
from finalfigure.spec.nodes import LogScale as LogScaleSpec


def check_scale(spec: object, name: str) -> None:
    """Reject a scale whose range, ticks or labels cannot be placed on an axis."""
    if isinstance(spec, BandScaleSpec):
        labels = [str(level) for level in spec.levels]
        if any(not label.strip() or label in ("nan", "inf", "-inf") for label in labels):
            raise ValueError(f"the {name} axis has a blank category")
    else:
        domain = [axis_number(spec, value) for value in spec.domain]
        if (domain[0] == domain[1] and not isinstance(spec, LinearScale)) or not math.isfinite(domain[1] - domain[0]):
            raise ValueError(f"the {name} domain needs two different ends, got {list(spec.domain)}")
        labels = [str(label) for label in spec.tick_labels]
        minor = spec.minor_ticks if isinstance(spec, LogScaleSpec) else None
        for tick in (*spec.ticks, *(minor or ())):
            if not min(domain) <= axis_number(spec, tick) <= max(domain):
                raise ValueError(f"{name} ticks must be inside the resolved {name} domain; "
                                 f"{tick!r} is outside the {name} domain")
    for label in labels:
        if any(unicodedata.category(char).startswith("C") for char in label.replace("\n", "")):
            raise ValueError(f"{name} label {label!r} has a character that cannot be drawn")


def position_scale(spec: object, start: float, end: float) -> Callable[[object], float]:
    """The function from a data value to its position between ``start`` and ``end``. A date or
    log axis is a straight line over day numbers or over log10."""
    if isinstance(spec, BandScaleSpec):
        band = _band(spec, start, end)
        return lambda v: band.center(v)
    low, high = (axis_number(spec, value) for value in spec.domain)
    scale = ContinuousScale(domain=(low, high), range=(start, end))
    return lambda v: scale(axis_number(spec, v))


def axis_number(spec: object, value: object) -> float:
    if isinstance(spec, TemporalScaleSpec):
        return day_number(value)
    if isinstance(spec, LinearScale) and spec.named and isinstance(value, str):
        if value not in spec.tick_labels:
            raise ValueError(f"this plot has no group {value!r}; its groups are {list(spec.tick_labels)}")
        return spec.ticks[spec.tick_labels.index(value)]
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"this scale needs numbers, got {value!r}") from exc
    if not isinstance(spec, LogScaleSpec):
        return number
    if not number > 0:
        raise ValueError(f"a log scale needs numbers above zero, got {value!r}")
    return math.log10(number)


def runs_backward(spec: object) -> bool:
    if isinstance(spec, BandScaleSpec) or spec is None or spec.domain is None:
        return False
    first, last = (axis_number(spec, end) for end in spec.domain)
    return first > last


def _band(spec: BandScaleSpec, start: float, end: float) -> RuntimeBandScale:
    return RuntimeBandScale(levels=tuple(map(str, spec.levels)), range=(start, end))


Axis = tuple[Callable[[object], float], list[float], list[str], RuntimeBandScale | None]


def _axis(spec: object, start: float, end: float) -> Axis:
    """The function from a value to its position, then the tick positions, their labels, and
    the band scale of a category axis."""
    if isinstance(spec, BandScaleSpec):
        band = _band(spec, start, end)
        return lambda v: band.center(v), [band.center(level) for level in band.levels], list(band.levels), band
    scale = position_scale(spec, start, end)
    return scale, [scale(tick) for tick in spec.ticks], [str(label) for label in spec.tick_labels], None


def _x_scale_and_ticks(fig: Figure, panel: Rect) -> Axis:
    return _axis(fig.scales["x"], panel.x, panel.x + panel.w)


def _y_scale_and_ticks(fig: Figure, panel: Rect) -> Axis:
    spec = fig.scales["y"]
    top, bottom = panel.y, panel.y + panel.h
    # The first category is at the top, and the lowest number is at the bottom.
    return _axis(spec, top, bottom) if isinstance(spec, BandScaleSpec) else _axis(spec, bottom, top)
