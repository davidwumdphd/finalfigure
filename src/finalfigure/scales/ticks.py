"""Round tick values and axis ranges, as d3 computes them (d3-array ticks, d3-scale nice).

A step below 1 is kept as minus its inverse, and ticks divide by it: that gives exactly 0.3
where multiplying gives 0.30000000000000004. Equal ends return early because log10(0) raises.
"""

import math
from collections.abc import Iterable, Iterator, Sequence
from itertools import pairwise

E10: float = math.sqrt(50)  # ~7.0710678
E5: float = math.sqrt(10)  # ~3.1622777
E2: float = math.sqrt(2)  # ~1.4142136


def tick_spec(start: float, stop: float, count: float) -> tuple[int, int, float]:
    """d3-array tickSpec. Returns (i1, i2, inc); inc<0 is the INVERTED-increment
    sentinel: tick values use i/-inc (division), not i*inc."""
    step = (stop - start) / max(0.0, count)
    power = math.floor(math.log10(step))
    error = step / 10.0**power
    factor = 10.0 if error >= E10 else 5.0 if error >= E5 else 2.0 if error >= E2 else 1.0

    if power >= 0:
        inc = 10.0**power * factor
        i1 = round(start / inc)
        i2 = round(stop / inc)
        if i1 * inc < start:
            i1 += 1
        if i2 * inc > stop:
            i2 -= 1
    else:
        inc = 10.0 ** (-power) / factor
        i1 = round(start * inc)
        i2 = round(stop * inc)
        if i1 / inc < start:
            i1 += 1
        if i2 / inc > stop:
            i2 -= 1
        inc = -inc

    if i2 < i1 and 0.5 <= count < 2:
        return tick_spec(start, stop, count * 2)
    return (int(i1), int(i2), inc)


def ticks(start: float, stop: float, count: float) -> list[float]:
    """d3-array ticks. count<=0 -> []; start==stop -> [start]; reversed domain
    preserved descending; uses i/-inc when inc<0 for float hygiene."""
    if not count > 0:
        return []
    if start == stop:
        return [start]
    reverse = stop < start
    if reverse:
        i1, i2, inc = tick_spec(stop, start, count)
    else:
        i1, i2, inc = tick_spec(start, stop, count)
    if not (i2 >= i1):
        return []
    n = i2 - i1 + 1
    if reverse:
        if inc < 0:
            return [(i2 - i) / -inc for i in range(n)]
        return [(i2 - i) * inc for i in range(n)]
    if inc < 0:
        return [(i1 + i) / -inc for i in range(n)]
    return [(i1 + i) * inc for i in range(n)]


def _denorm0(x: float) -> float:
    return 0.0 if x == 0.0 else x


def nice(start: float, stop: float, count: float) -> tuple[float, float]:
    """d3-scale linear nice(): fixed-point domain rounding (<=10 iters).
    start==stop returns (start, stop) unchanged. -0.0 normalized to 0.0."""
    if start == stop:
        return (start, stop)
    swap = stop < start
    if swap:
        start, stop = stop, start

    prestep: float | None = None
    for _ in range(10):
        step = tick_spec(start, stop, count)[2]
        if step == prestep:
            break
        if step > 0:
            start = math.floor(start / step) * step
            stop = math.ceil(stop / step) * step
        elif step < 0:
            start = math.ceil(start * step) / step
            stop = math.floor(stop * step) / step
        else:
            break
        prestep = step

    start, stop = _denorm0(start), _denorm0(stop)
    return (stop, start) if swap else (start, stop)


def nice_log(low: float, high: float) -> tuple[float, float]:
    """A log10 range, widened to end on round numbers."""
    steps = (1.0, 2.0, 5.0) if high - low >= 1.0 else (1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0)
    ends = [k + math.log10(m) for k in range(math.floor(low) - 1, math.ceil(high) + 2) for m in steps]
    return max(e for e in ends if e <= low + 1e-9), min(e for e in ends if e >= high - 1e-9)


def log_ticks(low: float, high: float) -> Iterator[tuple[list[float], list[float]]]:
    """Sets of round values inside a log10 range, most first, each with its unlabeled ticks."""
    powers = range(math.ceil(low - 1e-9), math.floor(high + 1e-9) + 1)

    def multiples(digits: Iterable[int]) -> list[float]:
        found = [float(f"{m}e{k}") for k in range(math.floor(low), math.ceil(high) + 1) for m in digits]
        return [v for v in found if low - 1e-9 <= math.log10(v) <= high + 1e-9]

    if len(powers) < 3:
        if len(ones := multiples((1, 2, 5))) >= 3:
            yield ones, [v for v in multiples(range(1, 10)) if v not in ones]
        for count in range(5, 1, -1):
            yield ticks(10.0**low, 10.0**high, count), []
    for step in range(max(1, math.ceil(len(powers) / 7)), len(powers)):
        shown = [float(f"1e{k}") for k in powers if k % step == 0]
        between = multiples(range(1, 10)) if step == 1 else [float(f"1e{k}") for k in powers]
        yield shown, [v for v in between if v not in shown]


_SUPERSCRIPT = str.maketrans("-0123456789", "\u207b\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079")


def power_texts(values: Sequence[float]) -> list[str] | None:
    """Labels such as 10\u2076, when every value is a power of ten and one is very large or small."""
    powers = [round(math.log10(v)) for v in values]
    if not powers or (max(powers) < 5 and min(powers) > -4) or any(
            float(f"1e{k}") != v for k, v in zip(powers, values)):
        return None
    return ["10" + str(k).translate(_SUPERSCRIPT) for k in powers]


def _tick_text(v: float) -> str:
    """The number as text: 2e-07 for very small or large magnitudes, else no trailing zeros."""
    if abs(v) < 1e-3 or abs(v) >= 1e6:
        return f"{v:g}"
    return _plain(v)


def _plain(v: float) -> str:
    return f"{v:.10f}".rstrip("0").rstrip(".")


def _scientific(v: float) -> str:
    digits, power = f"{v:.5e}".split("e")
    return f"{digits.rstrip('0').rstrip('.')}e{power}"


def tick_texts(values: Sequence[float]) -> list[str]:
    """The labels of one axis. When it crosses 1e6, all are plain (800000, 1000000) or, with
    more than eight digits or a value under 0.001, all scientific."""
    style = _tick_text
    sizes = [abs(v) for v in values if v]
    if sizes and min(sizes) < 1e6 <= max(sizes):
        style = _plain if min(sizes) >= 1e-3 and max(sizes) < 1e8 else _scientific
    labels = [style(v) if v else "0" for v in values]
    ordered = sorted(set(values))
    apart = min((b - a for a, b in pairwise(ordered)), default=abs(ordered[0]) / 1e3 if ordered else 0.0)
    if any(abs(float(label) - v) > apart / 1e3 for label, v in zip(labels, values)):  # rounded too much
        return [str(float(_denorm0(v))).removesuffix(".0") for v in values]
    return labels
