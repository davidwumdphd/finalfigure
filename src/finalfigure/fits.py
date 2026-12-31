"""Survival estimates and dose-response curves, from the readings themselves. Results do not
depend on the order of the rows."""

import math
from collections import Counter
from collections.abc import Sequence
from statistics import NormalDist
from typing import NamedTuple

from finalfigure.stats import student_t_critical


class SurvivalStep(NamedTuple):
    time: float
    survival: float
    low: float
    high: float
    at_risk: int
    events: int
    censored: int


def kaplan_meier(times: Sequence[float], events: Sequence[bool], ci: float) -> list[SurvivalStep]:
    """The share still event-free from time 0 and from each time a follow-up ended. The interval
    is pointwise, from Greenwood's variance on the log-log scale."""
    if min(times) < 0.0:
        raise ValueError(f"survival times start at zero, got {min(times)!r}")
    z = NormalDist().inv_cdf((1.0 + ci) / 2.0)
    ended = Counter(times)
    died = Counter(time for time, event in zip(times, events, strict=True) if event)
    steps, at_risk, survival, variance = [], len(times), 1.0, 0.0
    for time in sorted({0.0, *ended}):
        if died[time]:
            survival *= (at_risk - died[time]) / at_risk
            if at_risk > died[time]:
                variance += died[time] / (at_risk * (at_risk - died[time]))
        low = high = survival
        if 0.0 < survival < 1.0:
            spread = math.exp(z * math.sqrt(variance) / -math.log(survival))
            low, high = survival**spread, survival ** (1.0 / spread)
        steps.append(SurvivalStep(time, survival, low, high, at_risk, died[time], ended[time] - died[time]))
        at_risk -= ended[time]
    return steps


class DoseCurve(NamedTuple):
    """``bottom + (top - bottom) / (1 + (ec50 / dose) ** slope)``. The slope is negative when
    the response falls with the dose."""

    bottom: float
    top: float
    log_ec50: float
    slope: float
    error: float  # the standard error of log_ec50, or infinity when the data do not settle it
    freedom: int

    def at(self, dose: float) -> float:
        return self.bottom + (self.top - self.bottom) * _logistic(self.slope * (math.log(dose) - self.log_ec50))

    def ec50_interval(self, ci: float) -> tuple[float, float]:
        reach = student_t_critical(self.freedom, ci) * self.error
        return math.exp(self.log_ec50 - reach), math.exp(self.log_ec50 + reach)


_ROUNDS = 200


def _logistic(power: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-700.0, min(700.0, power))))


def fit_dose_response(
    doses: Sequence[float], responses: Sequence[float],
    bottom: float | None = None, top: float | None = None,
) -> DoseCurve:
    """The least-squares four-parameter logistic curve. ``bottom`` and ``top`` hold an end of
    the curve at a known value."""
    if min(doses) <= 0.0:
        raise ValueError(f"a dose-response curve needs doses above zero, got {min(doses)!r}; "
                         "leave out the untreated wells, and hold that end of the curve with bottom= or top=")
    rows = sorted((math.log(dose), response) for dose, response in zip(doses, responses, strict=True))
    center = rows[len(rows) // 2][0]
    us, ends = [u - center for u, _ in rows], [bottom, top]
    moving = [i for i in range(4) if i > 1 or ends[i] is None]  # of bottom, top, slope and offset
    if len(set(us)) < len(moving) or len(rows) <= len(moving):
        raise ValueError(f"this dose-response curve needs at least {len(moving)} different doses and "
                         f"{len(moving) + 1} readings, got {len(set(us))} and {len(rows)}")
    base = min(y for _, y in rows)
    size = max(y for _, y in rows) - base
    if not size:
        raise ValueError("the response is the same at every dose, so there is no curve to fit")
    ys = [(y - base) / size for _, y in rows]
    ends = [None if end is None else (end - base) / size for end in ends]

    def best_ends(slope: float, offset: float) -> tuple[float, list[float]]:
        """The best free ends for one slope and offset, and how far off they leave the curve."""
        shares = [_logistic(slope * u + offset) for u in us]
        columns = [[1.0 - s for s in shares], shares]
        used = [column for end, column in zip(ends, columns) if end is None]
        rest = [y - (ends[0] or 0.0) * a - (ends[1] or 0.0) * b for y, a, b in zip(ys, *columns)]
        found = _solve([[_dot(a, b) for b in used] for a in used], [_dot(a, rest) for a in used])
        if found is None:
            return math.inf, []
        spare = iter(found)
        both = [next(spare) if end is None else end for end in ends]
        return math.fsum((y - both[0] * a - both[1] * b) ** 2 for y, a, b in zip(ys, *columns)), both

    # Look over a coarse grid first, so that the refinement starts in the right valley.
    signs = (1.0,) if ends == [None, None] else (1.0, -1.0)
    tries = [(sign * steep, -sign * steep * (us[0] + i * (us[-1] - us[0]) / 24.0))
             for i in range(25) for steep in (0.3, 0.5, 0.8, 1.2, 2.0, 4.0, 8.0) for sign in signs]
    start = min(tries, key=lambda pair: best_ends(*pair)[0])
    worst, both = best_ends(*start)
    values = [*both, *start]

    # Levenberg-Marquardt: steps shorten until the fit improves, and lengthen as it settles.
    # Each step moves the slope and offset, and the free ends follow to their best place.
    damping, settled = 1e-3, False
    for _ in range(_ROUNDS):
        off, products = _slopes(us, ys, values, moving)
        damped = [[v + (damping * v if i == j and moving[i] > 1 else 0.0) for j, v in enumerate(row)]
                  for i, row in enumerate(products)]
        step = _solve(damped, off)
        slope, offset = (value + change for value, change in zip(values[2:], (step or (0.0, 0.0))[-2:]))
        next_worst, both = best_ends(slope, offset)
        if step is None or abs(slope) > 2.0 * abs(values[2]) + 1.0 or not next_worst < worst:
            damping *= 4.0
            settled = damping > 1e12  # no step of any length is better
        else:
            settled = worst - next_worst <= 1e-13 * worst or next_worst < 1e-26
            worst, values = next_worst, [*both, slope, offset]
            damping = max(damping / 6.0, 1e-12)
        if settled:
            break

    low, high, slope, offset = values
    middle = -offset / slope
    freedom, variance = len(rows) - len(moving), -1.0
    # A curve that jumps between two doses has no reading on its slope to place the middle.
    if settled and any(0.01 < _logistic(slope * u + offset) < 0.99 for u in us):
        toward = [0.0, 0.0, -middle / slope, -1.0 / slope][-len(moving):]  # how the middle follows each value
        spread = _solve(_slopes(us, ys, values, moving)[1], toward)
        variance = _dot(toward, spread) * worst / freedom if spread else -1.0
    if low > high:
        low, high, slope = high, low, -slope
        if ends != [None, None]:
            held = "bottom" if ends[0] is not None else "top"
            raise ValueError(f"{held}={bottom if held == 'bottom' else top:g} is at the other end of these readings; "
                             f"hold {'top' if held == 'bottom' else 'bottom'}= instead")
    return DoseCurve(base + size * low, base + size * high, center + middle, slope,
                     math.sqrt(variance) if variance >= 0.0 else math.inf, freedom)


def _slopes(
    us: Sequence[float], ys: Sequence[float], values: Sequence[float], moving: Sequence[int],
) -> tuple[list[float], list[list[float]]]:
    """The least-squares equations for a small change of the ``moving`` values."""
    low, high, slope, offset = values
    off, rows = [], []
    for u, y in zip(us, ys, strict=True):
        s = _logistic(slope * u + offset)
        tilt = (high - low) * s * (1.0 - s)
        off.append(y - low * (1.0 - s) - high * s)
        rows.append([[1.0 - s, s, tilt * u, tilt][i] for i in moving])
    columns = list(zip(*rows))
    return [_dot(column, off) for column in columns], [[_dot(a, b) for b in columns] for a in columns]


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return math.fsum(x * y for x, y in zip(a, b, strict=True))


def _solve(matrix: list[list[float]], right: Sequence[float]) -> list[float] | None:
    """The solution of a small set of linear equations, or None when it has no single one."""
    n = len(right)
    rows = [[*row, value] for row, value in zip(matrix, right, strict=True)]
    size = [max(map(abs, row[:n])) for row in rows]
    if not all(size):
        return None
    for i in range(n):
        best = max(range(i, n), key=lambda r: abs(rows[r][i]) / size[r])
        if abs(rows[best][i]) <= 1e-13 * size[best]:
            return None
        rows[i], rows[best] = rows[best], rows[i]
        size[i], size[best] = size[best], size[i]
        for r in range(i + 1, n):
            factor = rows[r][i] / rows[i][i]
            rows[r] = [a - factor * b for a, b in zip(rows[r], rows[i])]
    found = [0.0] * n
    for i in reversed(range(n)):
        found[i] = (rows[i][n] - math.fsum(rows[i][j] * found[j] for j in range(i + 1, n))) / rows[i][i]
    return found
