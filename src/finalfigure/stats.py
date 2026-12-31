"""The statistics behind binning, regression, smoothing, densities and box plots.

Callers pass finite numbers and settings that the transform classes have checked. Each
result depends only on the set of values, bit for bit, never on the order of the rows:
sums use ``math.fsum``, and a zero is always emitted as ``0.0``, never ``-0.0``.
"""

import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import groupby, pairwise


def normalize_zero(v: float) -> float:
    """``v``, with ``-0.0`` turned into ``0.0``."""
    return 0.0 if v == 0.0 else v


# Arithmetic leaves small errors: 0.1 + 0.2 is not 0.3, and 45.3 - 45 is not either. A gap this
# small, as a share of the whole range, is one of them, and no drawing could show it.
ROUNDING = 1e-11


def rounding(size: float, span: float) -> float:
    """How far rounding can move numbers as large as ``size`` that cover ``span``."""
    return max(3.0 * math.ulp(size), ROUNDING * span)


def merged(values: Iterable[float]) -> dict[float, float]:
    """The number to use for each of ``values``: the shortest of those that only rounding sets
    apart. The gap is judged by the range, not by the size of the numbers, since clock times a
    millisecond apart are large. Two whole numbers always differ, since long ones can be names."""
    numbers = sorted({value for value in values if math.isfinite(value)})
    out: dict[float, float] = {}
    group: list[float] = []

    def joins(value: float) -> bool:
        first = group[0]
        near = rounding(first, min(abs(first), numbers[-1] - numbers[0]))
        return value - first <= near and not (float(value).is_integer() and any(float(v).is_integer() for v in group))

    for value in [*numbers, math.inf]:
        if group and not joins(value):
            shortest = min(group, key=lambda v: (not float(v).is_integer(), len(repr(v)), v))
            out |= dict.fromkeys(group, shortest)
            group = []
        group.append(value)
    return out


def duration(time: float) -> float:
    """A follow-up time without its rounding error. It is judged by itself, so that no other
    time, of this group or another, can change a tie."""
    return time if float(time).is_integer() else float(f"{time:.10g}")


def quantile_type7(values: Sequence[float], p: float) -> float:
    """Quantile by linear interpolation (Hyndman and Fan 1996, type 7), the default of
    R, NumPy and d3."""
    xs = sorted(values)
    h = (len(xs) - 1) * p
    lo = math.floor(h)
    if lo >= len(xs) - 1:
        return normalize_zero(float(xs[-1]))
    return normalize_zero(float(xs[lo] + (h - lo) * (xs[lo + 1] - xs[lo])))


def _snap_step_125(raw: float, column: str) -> float:
    """The smallest ``m * 10^e`` with ``m in {1, 2, 5}`` and step >= raw.
    Candidates increase monotonically across (exponent, m), and the scan
    starts one decade below ``floor(log10(raw))`` to absorb libm log10
    rounding at exact powers (exact powers land on themselves; ties
    impossible)."""
    e = math.floor(math.log10(raw))
    for exp in (e - 1, e, e + 1):
        for m in (1, 2, 5):
            step = float(f"{m}e{exp}")
            if math.isfinite(step) and step >= raw:
                return step
    raise ValueError(
        f"column {column!r} nice bin step overflows for raw step {raw!r}")


def _decimal(value: float) -> Fraction:
    """The decimal a float prints as. Edges computed from these land exactly on
    decimal data, where binary steps drift (3 * 0.2 > 0.6)."""
    return Fraction(repr(float(value)))


# Each bin becomes a table row and a drawable mark, including empty bins.
_MAX_BINS = 100_000


def _near(lo: float, hi: float, step: float) -> float:
    """How close to an edge a value is on it."""
    return min(rounding(max(abs(lo), abs(hi)), hi - lo), step / 1000.0)


def _grid_edges(values: Sequence[float], step: float, start: float | None) -> list[float]:
    """Width-path grid: ``edges[i] = first + i * step`` in decimal arithmetic
    until ``edges[-1]`` reaches the largest value, with at least one bin. ``first`` is the
    declared start or the floor anchor ``floor(lo / step) * step``. Values that all sit on
    edges, such as scores in bins of 1, get one bin each, centered on them unless ``start``
    is declared, because the last bin would hold two of them."""
    lo, hi = min(values), max(values)
    if start is None and not math.isfinite(lo / step):
        raise ValueError("bin step is too fine for the data magnitude")
    width = _decimal(step)
    slack = Fraction(_near(lo, hi, step)) / width  # so that no value on an edge adds a bin
    anchor = (_decimal(start) if start is not None
              else math.floor(_decimal(lo) / width + slack) * width)
    single = all(abs(place - round(place)) <= slack for v in set(values) for place in [(_decimal(v) - anchor) / width])
    if single and start is None:
        anchor -= width / 2
    first = float(anchor)
    if first + step <= first:
        raise ValueError("bin edges are not strictly increasing; increase the bin width")
    if first + _MAX_BINS * step < hi:
        raise ValueError(f"histogram exceeds {_MAX_BINS} bins; increase the bin width")
    reach = (_decimal(hi) - anchor) / width
    count = math.floor(reach + slack) + 1 if single else max(1, math.ceil(reach - slack))
    return [float(anchor + i * width) for i in range(count + 1)]


def _check_edges(edges: Sequence[float], column: str) -> None:
    """Edges must be finite and rise, since each one is a row key."""
    if not all(map(math.isfinite, edges)):
        raise ValueError(f"column {column!r} bin edges are too large to represent")
    for a, b in zip(edges, edges[1:]):
        if not a < b:
            raise ValueError(
                f"column {column!r} bin edges are not strictly increasing "
                f"({a!r} >= {b!r}); the bin step is too fine for the data "
                f"magnitude")


def bin_edges(
    values: Sequence[float],
    column: str,
    *,
    count: int = 0,
    width: float = 0.0,
    start: float | None = None,
) -> tuple[float, ...]:
    """Histogram bin edges from ``width`` and an optional ``start``, or from ``count``.
    With neither, a rounded step near Sturges's bin count."""
    if count > _MAX_BINS:
        raise ValueError(f"histogram exceeds {_MAX_BINS} bins; reduce the bin count")
    if not values:
        raise ValueError(f"column {column!r} is empty; cannot compute bin edges")
    lo = min(values)
    hi = max(values)
    if width > 0.0:
        edges = _grid_edges(values, width, start)
    elif lo == hi:
        raise ValueError(
            f"column {column!r} has degenerate extent (min == max == {lo!r}); declare width and start")
    elif count > 0:
        first = _decimal(lo)
        step = (_decimal(hi) - first) / count
        edges = [float(first + i * step) for i in range(count + 1)]
    else:
        k = math.ceil(math.log2(len(values))) + 1
        step = _snap_step_125((hi - lo) / k, column)
        edges = _grid_edges(values, step, None)
    out = tuple(normalize_zero(float(e)) for e in edges)
    _check_edges(out, column)
    return out


def bin_counts(
    values: Sequence[float],
    edges: Sequence[float],
    column: str,
    *,
    start: float | None = None,
) -> tuple[int, ...]:
    """Values in each bin. A bin holds its left edge, and the last one both its edges."""
    counts = [0] * (len(edges) - 1)
    near = _near(edges[0], edges[-1], min(b - a for a, b in pairwise(edges)))
    for v in values:
        if start is not None and v < start - near:
            raise ValueError(f"column {column!r} value {v!r} is below the declared bin start {start!r}")
        counts[min(max(bisect_right(edges, v + near), 1), len(counts)) - 1] += 1
    return tuple(counts)


# --- ordinary least squares + confidence critical value ------------------


@dataclass(frozen=True)
class LinearRegression:
    """A least-squares line, with what its confidence band needs."""

    n: int
    x_origin: float
    y_origin: float
    local_x_mean: float
    sxx: float
    local_intercept: float
    slope: float
    residual_sum_squares: float
    x_min: float
    x_max: float

    def predict(self, x: float) -> float:
        local_y = self.local_intercept + self.slope * (x - self.x_origin)
        return normalize_zero(self.y_origin + local_y)

    def centered_x(self, x: float) -> float:
        return (x - self.x_origin) - self.local_x_mean


def _origin(lo: float, hi: float) -> float:
    # Shift nearby values before computing the mean. Within a factor of two,
    # the subtraction is exact, even when the absolute mean would round.
    return lo if hi - lo < min(abs(lo), abs(hi)) else 0.0


def ordinary_least_squares(
    x_values: Sequence[float],
    y_values: Sequence[float],
    x_column: str,
) -> LinearRegression:
    n = len(x_values)
    if n < 2:
        raise ValueError(f"regression requires at least 2 rows, got {n}")
    x_min, x_max = min(x_values), max(x_values)
    x_origin = _origin(x_min, x_max)
    y_origin = _origin(min(y_values), max(y_values))
    if x_origin:
        x_values = [x - x_origin for x in x_values]
    if y_origin:
        y_values = [y - y_origin for y in y_values]
    x_mean = math.fsum(x_values) / n
    y_mean = math.fsum(y_values) / n
    sxx = math.fsum((x - x_mean) ** 2 for x in x_values)
    if x_min == x_max or sxx == 0.0:
        raise ValueError(
            f"regression x column {x_column!r} has zero variance "
            "(all x values are equal)"
        )
    sxy = math.fsum(
        (x - x_mean) * (y - y_mean)
        for x, y in zip(x_values, y_values, strict=True)
    )
    slope = sxy / sxx
    intercept = y_mean - slope * x_mean
    residual_sum_squares = math.fsum(
        (y - (intercept + slope * x)) ** 2
        for x, y in zip(x_values, y_values, strict=True)
    )
    return LinearRegression(
        n=n,
        x_origin=x_origin,
        y_origin=y_origin,
        local_x_mean=x_mean,
        sxx=sxx,
        local_intercept=intercept,
        slope=slope,
        residual_sum_squares=residual_sum_squares,
        x_min=x_min,
        x_max=x_max,
    )


def _beta_continued_fraction(a: float, b: float, x: float) -> float:
    """The continued fraction 1/(1 + d1/(1 + d2/(1 + ...))) of the incomplete beta function, from
    https://dlmf.nist.gov/8.17.E22, worked from its 400th term inward."""
    value = 1.0
    for m in range(200, 0, -1):
        even = m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m))
        odd = -(a + m - 1) * (a + b + m - 1) * x / ((a + 2 * m - 2) * (a + 2 * m - 1))
        value = 1.0 + odd / (1.0 + even / value)
    return 1.0 / value


def _regularized_incomplete_beta(x: float, a: float, b: float) -> float:
    """Regularized incomplete beta with the pinned symmetry branch."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log1p(-x)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _beta_continued_fraction(a, b, x) / a
    return 1.0 - bt * _beta_continued_fraction(b, a, 1.0 - x) / b


def _student_t_cdf_nonnegative(t: float, df: int) -> float:
    """Student t CDF for finite ``t >= 0`` and integer ``df >= 1``."""
    z = df / (df + t * t)
    return 1.0 - 0.5 * _regularized_incomplete_beta(z, df / 2.0, 0.5)


def student_t_critical(df: int, ci: float) -> float:
    """Two-sided Student t critical value for confidence level ``ci``.

    The positive quantile at ``p = 1 - (1 - ci) / 2`` is found by exactly
    128 bisection iterations on ``[0, 1e6]``. The bracket is validated first;
    extreme accepted confidence levels raise instead of silently clamping.
    """
    p = 1.0 - (1.0 - ci) / 2.0
    lo = 0.0
    hi = 1e6
    if _student_t_cdf_nonnegative(hi, df) < p:
        raise ValueError(
            f"Student t critical value exceeds bisection bracket [0.0, "
            f"1000000.0] for df={df}, ci={ci!r}"
        )
    for _ in range(128):
        mid = (lo + hi) / 2.0
        if _student_t_cdf_nonnegative(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return normalize_zero((lo + hi) / 2.0)


# --- rolling mean + LOESS -------------------------------------------------


def summarize(values: Sequence[float], center: str, error: str, ci: float) -> tuple[float, float, float]:
    """The center of some values, then the low and high end of their error bar. A geometric
    mean and its error are worked out on logs. The order of the values does not matter."""
    logs = center == "geomean"
    if len(set(values)) == 1 and (values[0] > 0 or not logs):  # exact, where a sum could round
        return (normalize_zero(float(values[0])),) * 3
    used = sorted(map(math.log, values) if logs else values)
    n = len(used)
    middle = quantile_type7(used, 0.5) if center == "median" else math.fsum(used) / n
    if error == "none":
        low = high = middle
    elif error == "range":
        low, high = used[0], used[-1]
    elif error == "iqr":
        low, high = quantile_type7(used, 0.25), quantile_type7(used, 0.75)
    else:
        reach = math.sqrt(math.fsum((value - middle) ** 2 for value in used) / (n - 1))
        if error != "sd":
            reach /= math.sqrt(n)
        if error == "ci":
            reach *= student_t_critical(n - 1, ci)
        low, high = middle - reach, middle + reach
    ends = (middle, low, high)
    return tuple(normalize_zero(math.exp(end) if logs else end) for end in ends)


def rolling_mean(
    x_values: Sequence[float],
    y_values: Sequence[float],
    *,
    window: int,
    keys: Sequence[str] | None = None,
) -> list[tuple[float, float, float, str]]:
    """``(x, y, mean, key)`` rows in x order. Rows that share an x are ordered by key, or
    by y without keys. An even window reaches one row further right than left."""
    pairs = zip(x_values, y_values, strict=True)
    if keys is not None:
        ordered = sorted(((x, y, key) for (x, y), key in zip(pairs, keys, strict=True)),
                         key=lambda row: (row[0], row[2]))
    else:
        # Equal rows are numbered, so that each still has its own key.
        ordered = [(x, y, f"{x}/{y}/{i}")
                   for (x, y), same in groupby(sorted(pairs)) for i, _ in enumerate(same)]
    rows = []
    for i, (x, y, key) in enumerate(ordered):
        near = ordered[max(0, i - (window - 1) // 2):i + window // 2 + 1]
        rows.append((x, y, normalize_zero(math.fsum(row[1] for row in near) / len(near)), key))
    return rows


def loess(
    x_values: Sequence[float],
    y_values: Sequence[float],
    *,
    span: float,
) -> list[tuple[float, float]]:
    """``(x, fit)`` at each distinct x: local lines with tricube weights and no robustness
    passes. Where all neighbors share one x, the fit is their weighted mean."""
    n = len(x_values)
    if n < 2:
        raise ValueError(f"loess requires at least 2 rows, got {n}")
    rows = sorted(zip(x_values, y_values, strict=True))
    k = max(2, math.ceil(span * n))
    result = []
    for x0 in sorted(set(x_values)):
        neighbors = sorted(
            rows,
            key=lambda row: (abs(row[0] - x0), row[0], row[1]),
        )[:k]
        d_max = max(abs(x - x0) for x, _ in neighbors)
        if not d_max:
            # The cut would keep only the lowest of the rows at this x. At any other
            # distance, the rows it splits have no weight.
            neighbors = [row for row in rows if row[0] == x0]
        # Center at the evaluation point so a large x offset cannot cancel
        # the local variance. The fitted value is then the local intercept.
        weighted = []
        for x, y in neighbors:
            dx = x - x0
            ratio = abs(dx) / d_max if d_max else 0.0
            weighted.append((dx, y, (1.0 - ratio**3) ** 3))
        sw = math.fsum(weight for _, _, weight in weighted)
        swx = math.fsum(weight * x for x, _, weight in weighted)
        swy = math.fsum(weight * y for _, y, weight in weighted)
        swxx = math.fsum(weight * x * x for x, _, weight in weighted)
        swxy = math.fsum(weight * x * y for x, y, weight in weighted)
        denom = sw * swxx - swx * swx
        if len({y for _, y in neighbors}) == 1:
            fitted = neighbors[0][1]  # exact, so a flat line stays flat
        elif denom == 0.0:
            fitted = swy / sw
        else:
            slope = (sw * swxy - swx * swy) / denom
            fitted = (swy - slope * swx) / sw
        if not math.isfinite(fitted):
            raise ValueError(
                f"loess produced non-finite smooth value {fitted!r} at x={x0!r}"
            )
        result.append((x0, normalize_zero(fitted)))
    return result


# --- Gaussian kernel density estimation ----------------------------------


def silverman_bandwidth(values: Sequence[float], column: str) -> float:
    """Silverman's rule of thumb using sample SD and the type-7 IQR."""
    n = len(values)
    mean = math.fsum(values) / n
    variance = math.fsum((value - mean) ** 2 for value in values) / (n - 1)
    sd = math.sqrt(variance)
    if min(values) == max(values) or sd == 0.0:
        raise ValueError(
            f"density column {column!r} has zero variance; "
            "cannot choose a Silverman bandwidth"
        )
    iqr = quantile_type7(values, 0.75) - quantile_type7(values, 0.25)
    scale = sd if iqr == 0.0 else min(sd, iqr / 1.34)
    bandwidth = 0.9 * scale * n ** (-0.2)
    if not math.isfinite(bandwidth) or bandwidth <= 0.0:
        raise ValueError(
            f"density column {column!r} produced invalid Silverman "
            f"bandwidth {bandwidth!r}"
        )
    return bandwidth


_DENSITY_POINTS = 100
_MAX_DENSITY_POINTS = 10_000


def _density_grid(
    values: Sequence[float],
    column: str,
    bandwidth: float,
    grid: Sequence[float | int] | None,
) -> tuple[float, ...]:
    if grid is None:
        lo = min(values) - 3.0 * bandwidth
        hi = max(values) + 3.0 * bandwidth
        # Points further apart than the bandwidth would step over narrow peaks.
        needed = (hi - lo) / (0.5 * bandwidth)
        if not needed <= _MAX_DENSITY_POINTS - 1:
            raise ValueError(
                f"density column {column!r} spans {(hi - lo) / bandwidth:.3g} times its "
                "smoothing bandwidth, so the curve could not be seen. Remove the extreme "
                "values, or set bandwidth or grid"
            )
        count = max(_DENSITY_POINTS, math.ceil(needed) + 1)
    else:
        lo, hi = grid[0], grid[1]
        count = int(grid[2])
    step = (hi - lo) / (count - 1)
    points = [lo + i * step for i in range(count)]
    points[-1] = hi
    out = tuple(normalize_zero(float(point)) for point in points)
    _check_edges(out, f"{column} density grid")
    return out


def gaussian_kde(
    values: Sequence[float],
    column: str,
    *,
    bandwidth: float = 0.0,
    grid: Sequence[float | int] | None = None,
) -> list[tuple[float, float]]:
    """``(x, density)`` on an even grid."""
    n = len(values)
    if n < 2:
        raise ValueError(f"density requires at least 2 rows, got {n}")
    effective_bandwidth = bandwidth or silverman_bandwidth(values, column)
    points = _density_grid(values, column, effective_bandwidth, grid)
    root_two_pi = math.sqrt(2.0 * math.pi)
    result = []
    ordered = sorted(values)
    # exp(-0.5 * 39**2) is exactly 0.0, so rows further away add nothing.
    reach = 39.0 * effective_bandwidth
    for x0 in points:
        near = ordered[bisect_left(ordered, x0 - reach):bisect_right(ordered, x0 + reach)]
        kernel_sum = math.fsum(
            math.exp(-0.5 * ((x0 - value) / effective_bandwidth) ** 2)
            for value in near
        )
        density = kernel_sum / n / effective_bandwidth / root_two_pi
        if not math.isfinite(density):
            raise ValueError(
                f"density bandwidth {effective_bandwidth!r} produced "
                f"non-finite density {density!r} at x={x0!r}"
            )
        result.append((x0, normalize_zero(density)))
    return result


def relative_density(values: Sequence[float], column: str, *, bandwidth: float = 0.0) -> list[float]:
    """The density at each of the sorted ``values``, as a share of the highest."""
    if values[0] == values[-1]:
        return [1.0] * len(values)
    points = gaussian_kde(values, column, bandwidth=bandwidth)
    start, step = points[0][0], (points[-1][0] - points[0][0]) / (len(points) - 1)
    heights = []
    for value in values:
        i = min(int((value - start) / step), len(points) - 2)
        left, right = points[i][1], points[i + 1][1]
        heights.append(left + (right - left) * ((value - start) / step - i))
    top = max(heights)
    return [height / top for height in heights]


# --- Tukey box statistics -------------------------------------------------


@dataclass(frozen=True)
class BoxStatistics:
    """Type-7 quartiles and nearest-inside Tukey whisker endpoints, which never enter the box."""

    q1: float
    median: float
    q3: float
    lo: float
    hi: float


def tukey_box_statistics(values: Sequence[float], *, whisker: float) -> BoxStatistics:
    q1, median, q3 = (quantile_type7(values, p) for p in (0.25, 0.5, 0.75))
    # Rounding must not leave out a value that lies on the limit: 0.4 - 1.5 * (0.6 - 0.4) > 0.1.
    reach = whisker * (q3 - q1) + rounding(max(map(abs, values)), max(values) - min(values))
    return BoxStatistics(
        q1=q1,
        median=median,
        q3=q3,
        lo=min(q1, *(value for value in values if value >= q1 - reach)),
        hi=max(q3, *(value for value in values if value <= q3 + reach)),
    )
