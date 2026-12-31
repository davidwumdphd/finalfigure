"""The transforms a layer can apply to its table before it is drawn.

Each stage replaces the previous table, and only the last one receives row keys. Results
do not depend on the order of the input rows.
"""

import math
from collections.abc import Callable, Iterable, Sequence
from itertools import groupby
from statistics import median

from finalfigure import fits, stats
from finalfigure.contour import contour_table
from finalfigure.spec.data import Column, Table
from finalfigure.spec.nodes import (
    Aggregate,
    Bin,
    BoxStats,
    ContourTransform,
    Density,
    DoseResponse,
    Regress,
    Sina,
    Smooth,
    Summary,
    Survival,
    TransformSpec,
)

_REDUCERS = {
    "mean": lambda values: math.fsum(values) / len(values),
    "median": lambda values: stats.quantile_type7(values, 0.5),
    "sum": math.fsum,
    "min": min,
    "max": max,
}
# Exact integer totals and midpoints, rounded to a float only once.
_INT_REDUCERS = {
    "sum": sum,
    "mean": lambda values: sum(values) / len(values),
    "median": median,
}


def default_key_column(transform: TransformSpec) -> str:
    """The output column that identifies a row when the layer names no key."""
    match transform:
        case Bin():
            return "bin_start"
        case Aggregate():
            return transform.by
        case Smooth(method="rolling") | BoxStats(output="outliers") | Sina():
            return "source_key"
        case Summary() | Survival() | DoseResponse():
            return "row"
        case Regress() | Smooth() | Density(output="density"):
            return "x"
        case Density():
            return "value"
        case BoxStats():
            return "level"
        case ContourTransform():
            return "contour_key"
    raise TypeError(f"no default key column is registered for transform {type(transform).__name__}")


class _TransformInput:
    """A table and the fits made from it, which several layers may share."""

    def __init__(self, table: Table, *, logs: tuple[bool, bool] = (False, False)) -> None:
        self.table = table
        self.logs = logs  # whether the x and y axes are logarithmic
        self._fits: dict[tuple[str, str], stats.LinearRegression] = {}
        self._boxes: dict[tuple[str, str, tuple[str, ...], float], list[_Box]] = {}

    def run(self, transforms: Sequence[TransformSpec]) -> Table:
        table = self.table
        for transform in transforms:
            # Only the first stage of each layer reads the shared input.
            source = self if table is self.table else _TransformInput(table, logs=self.logs)
            try:
                table = source._apply(transform)
            except OverflowError as error:
                raise ValueError(
                    f"the numbers are too large for {type(transform).__name__}; "
                    "divide them by a power of ten first") from error
        return table

    def _apply(self, t: TransformSpec) -> Table:
        table = self.table
        match t:
            case Bin():
                return _run_bin(table, t)
            case Aggregate():
                return _run_aggregate(table, t)
            case Summary():
                return _run_summary(table, t)
            case Regress():
                fields = (t.x, t.y)
                if fields not in self._fits:
                    x, y = table.numbers(t.x, "Regress x"), table.numbers(t.y, "Regress y")
                    self._fits[fields] = stats.ordinary_least_squares(x, y, t.x)
                return _run_regress(self._fits[fields], t, self.logs)
            case Survival():
                return _run_survival(table, t)
            case DoseResponse():
                return _run_dose_response(table, t, self.logs[0])
            case Smooth():
                return _run_smooth(table, t)
            case Density():
                return _run_density(table, t, any(self.logs))
            case BoxStats():
                group = (t.value, t.by, tuple(t.levels), t.whisker)
                if group not in self._boxes:
                    self._boxes[group] = _box_groups(table, t)
                boxes = self._boxes[group]
                return _run_box_stats(boxes, t) if t.output == "stats" else _run_box_outliers(table, boxes, t)
            case Sina():
                return _run_sina(table, t, any(self.logs))
            case ContourTransform():
                return contour_table(table, t)
        raise TypeError(f"no transform executor is registered for {type(t).__name__}")


def run_transforms(table: Table, transforms: Sequence[TransformSpec]) -> Table:
    return _TransformInput(table).run(transforms)


def _run_bin(table: Table, t: Bin) -> Table:
    values = table.numbers(t.field, "Bin")
    edges = stats.bin_edges(values, t.field, count=t.count, width=t.width, start=t.start)
    counts = stats.bin_counts(values, edges, t.field, start=t.start)
    return Table.from_rows(
        {"bin_start": "f64", "bin_end": "f64", "count": "i64", "zero": "f64"},
        ((lo, hi, count, 0.0) for lo, hi, count in zip(edges, edges[1:], counts)))


def _run_aggregate(table: Table, t: Aggregate) -> Table:
    """One row per group, in numeric or alphabetical order."""
    by = table.column(t.by)
    if None in by.values:
        raise ValueError(f"Aggregate group column {t.by!r} contains missing values")
    rows_in: dict[object, list[int]] = {}
    for i, value in enumerate(table.numbers(t.by, "Aggregate") if by.dtype == "f64" else by.values):
        rows_in.setdefault(value, []).append(i)
    groups = sorted(rows_in)  # type: ignore[type-var]

    columns = [Column(t.by, by.dtype, tuple(groups), by.levels)]
    for field, op in zip(t.fields, t.ops, strict=True):
        name = f"{op}_{field}"
        if name in [column.name for column in columns]:
            raise ValueError(
                f"Aggregate output column {name!r} collides with another output column of the same table; "
                "rename the input column or drop the duplicate (op, field) pair")
        column = table.column(field)
        if op == "count":
            columns.append(Column(name, "i64", tuple(len(rows_in[group]) for group in groups)))
            continue
        values: Sequence = table.numbers(field, f"Aggregate {op!r}")
        reduce = _REDUCERS[op]
        if column.dtype == "i64" and op in _INT_REDUCERS:
            values, reduce = column.values, _INT_REDUCERS[op]
        columns.append(Column(name, "f64", tuple(
            stats.normalize_zero(float(reduce([values[i] for i in rows_in[group]]))) for group in groups)))
    return Table.of(columns, len(groups))


def _run_summary(table: Table, t: Summary) -> Table:
    """One row per group, in the order of the ``by`` columns."""
    values, by = table.numbers(t.value, "Summary"), [table.column(name) for name in t.by]
    if t.center == "geomean" and min(values) <= 0.0:
        raise ValueError(f"a geometric mean needs {t.value!r} above zero, got {min(values)!r}")
    ranks = [{name: i for i, name in enumerate(column.in_order(map(str, column.values)))} for column in by]
    rows_in: dict[tuple[int, ...], list[int]] = {}
    for i in range(table.n):
        group = tuple(rank[str(column.values[i])] for rank, column in zip(ranks, by))
        rows_in.setdefault(group, []).append(i)
    rows = []
    for _, members in sorted(rows_in.items()):
        first = [column.values[members[0]] for column in by]
        name = "/".join(map(str, first))
        key = "/".join(str(value).replace("/", "\\/") for value in first) if by[1:] else name
        if len(members) < 2 and t.error in ("sem", "sd", "ci"):
            raise ValueError(f"the group {name!r} has one value, and a {t.error.upper()} needs at least two; "
                             "use error='range' or 'none'")
        rows.append((*first, *stats.summarize([values[i] for i in members], t.center, t.error, t.ci),
                     len(members), key))
    dtypes = {column.name: column.dtype for column in by}
    return Table.from_rows({**dtypes, "center": "f64", "low": "f64", "high": "f64", "n": "i64", "row": "str"},
                           rows, {column.name: column.levels for column in by})


def _by_group(table: Table, by: str | None, rows: dict[str, str], run: Callable[[list[int]], Iterable[tuple]]) -> Table:
    """The rows ``run`` makes from each group's row numbers, after the group's own value."""
    if by is None:
        return Table.from_rows({**rows, "row": "str"},
                               ((*row, str(i)) for i, row in enumerate(run(list(range(table.n))))))
    column = table.column(by)
    names = list(map(str, column.values))
    made = []
    for name in column.in_order(names):
        members = [i for i, own in enumerate(names) if own == name]
        try:
            made += [(column.values[members[0]], *row, f"{name}/{i}") for i, row in enumerate(run(members))]
        except ValueError as error:
            raise ValueError(f"{by} {name!r}: {error}") from error
    return Table.from_rows({by: column.dtype, **rows, "row": "str"}, made, {by: column.levels})


_HAPPENED = {"1": True, "1.0": True, "True": True, "0": False, "0.0": False, "False": False}


def _run_survival(table: Table, t: Survival) -> Table:
    times, marks = table.durations(t.time, "Survival time"), list(map(str, table.column(t.event).values))
    if odd := sorted(set(marks) - _HAPPENED.keys()):
        raise ValueError(f"survival event column {t.event!r} needs 1 or True for an event and 0 or False "
                         f"without one, got {odd[0]!r}")
    events = [_HAPPENED[mark] for mark in marks]

    def curve(members: list[int]) -> list[tuple]:
        steps = fits.kaplan_meier([times[i] for i in members], [events[i] for i in members], t.ci)
        kept = [step for step in steps if step.censored] if t.output == "censored" else [
            step for step in steps if step.events or step in (steps[0], steps[-1])]
        return [(time, 100.0 * survival, 100.0 * low, 100.0 * high, at_risk, died)
                for time, survival, low, high, at_risk, died, _ in kept]

    numbers = dict.fromkeys(("time", "survival", "low", "high"), "f64")
    return _by_group(table, t.by, {**numbers, "at_risk": "i64", "events": "i64"}, curve)


def _run_dose_response(table: Table, t: DoseResponse, log_x: bool) -> Table:
    doses, responses = table.numbers(t.dose, "DoseResponse dose"), table.numbers(t.response, "DoseResponse")

    def curve(members: list[int]) -> list[tuple]:
        used = [doses[i] for i in members]
        fit = fits.fit_dose_response(used, [responses[i] for i in members], t.bottom, t.top)
        if t.output == "curve":
            # The curve bends around a dose, however wide the axis, so log spacing always counts.
            grid = _grid(min(used), max(used), t.grid_count, log=True)
            if not log_x:
                grid = _merged(grid, _grid(min(used), max(used), t.grid_count, log=False), log=False)
            return [(dose, fit.at(dose)) for dose in grid]
        middle = math.exp(fit.log_ec50)
        if not min(used) * (1.0 - 1e-9) <= middle <= max(used) * (1.0 + 1e-9):
            raise ValueError(f"the halfway dose, {middle:.3g}, is outside the tested doses ({min(used):g} to "
                             f"{max(used):g}); report it as {'below' if middle < min(used) else 'above'} that range")
        if math.isinf(fit.error):
            raise ValueError("the readings do not settle the halfway dose; test more doses around it, "
                             "or hold an end of the curve with bottom= or top=")
        return [(middle, *fit.ec50_interval(t.ci), fit.slope, fit.bottom, fit.top)]

    names = ("dose", "response") if t.output == "curve" else ("ec50", "low", "high", "slope", "bottom", "top")
    return _by_group(table, t.by, dict.fromkeys(names, "f64"), curve)


def _grid(low: float, high: float, count: int, *, log: bool) -> list[float]:
    """Evenly spaced x values, or evenly spaced on a log axis."""
    if log:
        lo, hi = math.log10(low), math.log10(high)
        grid = [10.0 ** (lo + i * (hi - lo) / (count - 1)) for i in range(count)]
    else:
        step = (high - low) / (count - 1)
        grid = [low + i * step for i in range(count)]
    grid[0], grid[-1] = low, high
    return grid


def _merged(grid: list[float], more: list[float], *, log: bool) -> list[float]:
    """Both sets of x values in order, without any too close to its neighbor to tell apart."""
    low, high = grid[0], grid[-1]
    place = math.log if log else float
    gap, out = (place(high) - place(low)) * 1e-9, [low]
    for x in sorted({*grid, *more}):
        if low < x < high and place(out[-1]) + gap < place(x) < place(high) - gap:
            out.append(x)
    return [*out, high] if high > low else out


def _bends(fit: stats.LinearRegression, t: Regress, logs: tuple[bool, bool]) -> list[float]:
    """Where to draw the fit. A straight line on a log y axis turns most where y is small, so
    it also gets points that are evenly spaced along that axis."""
    log_x = logs[0] and fit.x_min > 0
    xs = _grid(fit.x_min, fit.x_max, t.grid_count, log=log_x)
    low, high = sorted((fit.predict(fit.x_min), fit.predict(fit.x_max)))
    if logs[1] and 0 < low < high:
        more = [(y - fit.predict(fit.x_min)) / fit.slope + fit.x_min for y in _grid(low, high, t.grid_count, log=True)]
        xs = _merged(xs, more, log=log_x)
    return xs


def _run_regress(fit: stats.LinearRegression, t: Regress, logs: tuple[bool, bool]) -> Table:
    # A straight fit bends on a log axis, so its two ends are not enough there.
    log_x = logs[0] and fit.x_min > 0
    if t.output == "line":
        xs = _bends(fit, t, logs) if log_x or logs[1] else [fit.x_min, fit.x_max]
        return Table.from_rows({"x": "f64", "fit": "f64"}, ((x, fit.predict(x)) for x in xs))

    if fit.n < 3:
        raise ValueError(f"regression confidence band requires at least 3 rows, got {fit.n}")
    critical = stats.student_t_critical(fit.n - 2, t.ci)
    residual_standard_error = (fit.residual_sum_squares / (fit.n - 2)) ** 0.5
    rows = []
    for x in _bends(fit, t, logs):
        fitted = fit.predict(x)
        standard_error = residual_standard_error * (1.0 / fit.n + fit.centered_x(x) ** 2 / fit.sxx) ** 0.5
        radius = critical * standard_error
        rows.append((stats.normalize_zero(x), fitted,
                     stats.normalize_zero(fitted - radius), stats.normalize_zero(fitted + radius)))
    return Table.from_rows({"x": "f64", "fit": "f64", "ci_lo": "f64", "ci_hi": "f64"}, rows)


def _run_smooth(table: Table, t: Smooth) -> Table:
    x, y = table.numbers(t.x, "Smooth x"), table.numbers(t.y, "Smooth y")
    if t.method == "loess":
        return Table.from_rows({"x": "f64", "smooth": "f64"}, stats.loess(x, y, span=t.span))
    keys = None if t.key is None else table.labels(t.key)
    return Table.from_rows({"x": "f64", "value": "f64", "smooth": "f64", "source_key": "str"},
                           stats.rolling_mean(x, y, window=t.window, keys=keys))


def _run_density(table: Table, t: Density, log: bool) -> Table:
    """A density curve, or the edges of a violin that is widest at its peak. On a log axis,
    a violin has the density of the logarithms, or its shape would not match its values."""
    values = table.numbers(t.field, "Density")
    if t.output == "density":
        return Table.from_rows({"x": "f64", "density": "f64"},
                               stats.gaussian_kde(values, t.field, bandwidth=t.bandwidth, grid=t.grid))

    group = [value for value, level in zip(values, table.column(t.by).values, strict=True) if str(level) == t.level]
    if not group:
        raise ValueError(f"violin level {t.level!r} is absent from field {t.by!r}")
    if len(group) < 2:
        raise ValueError(f"violin level {t.level!r} has {len(group)} row(s); need >= 2")
    grid, log = t.grid, log and min(group) > 0.0
    if log:
        group, grid = [math.log10(value) for value in group], grid and [math.log10(value) for value in grid]
    points = stats.gaussian_kde(group, t.field, bandwidth=t.bandwidth, grid=grid)
    peak = max(density for _, density in points)
    if not peak:
        raise ValueError(f"the violin for {t.level!r} has no density on its grid; use a grid that covers its values")
    return Table.from_rows({"value": "f64", "pos_lo": "f64", "pos_hi": "f64"}, (
        (10.0 ** value if log else value, stats.normalize_zero(t.center - t.halfwidth * density / peak),
         stats.normalize_zero(t.center + t.halfwidth * density / peak))
        for value, density in points))


type _Members = list[tuple[float, int]]  # a level's values, each with its row
type _Box = tuple[str, _Members, stats.BoxStatistics]


def _level_groups(table: Table, t: BoxStats | Sina) -> dict[str, _Members]:
    kind = type(t).__name__
    groups: dict[str, _Members] = {level: [] for level in t.levels}
    values = table.numbers(t.value, f"{kind} value")
    for row, (value, level) in enumerate(zip(values, map(str, table.column(t.by).values), strict=True)):
        if level not in groups:
            raise ValueError(f"{kind} observed level {level!r} is absent from declared levels {t.levels!r}")
        groups[level].append((value, row))
    for level, members in groups.items():
        if not members:
            raise ValueError(f"{kind} declared level {level!r} has zero rows")
    return groups


def _box_groups(table: Table, t: BoxStats) -> list[_Box]:
    return [(level, members, stats.tukey_box_statistics([value for value, _ in members], whisker=t.whisker))
            for level, members in _level_groups(table, t).items()]


def _named(level: str, members: _Members, names: Sequence[str] | None) -> list[tuple[float, str, int]]:
    """Values with their keys and rows, in order. Without names, equal values are numbered, so
    that each still has its own key."""
    if names is not None:
        return sorted((value, names[row], row) for value, row in members)
    return sorted((value, f"{level}/{value}/{i}", row)
                  for value, same in groupby(sorted(members), key=lambda member: member[0])
                  for i, (_, row) in enumerate(same))


def _run_box_stats(boxes: list[_Box], t: BoxStats) -> Table:
    numbers = ("center", "x_lo", "x_hi", "q1", "median", "q3", "lo", "hi")
    parts = ("median", "whisker_lo", "whisker_hi")
    return Table.from_rows(
        {"level": "str", **dict.fromkeys(numbers, "f64"), **{f"key_{part}": "str" for part in parts}},
        ((level, float(center), center - t.box_halfwidth, center + t.box_halfwidth,
          box.q1, box.median, box.q3, box.lo, box.hi, *(f"{part}/{level}" for part in parts))
         for center, (level, _, box) in enumerate(boxes)))


def _run_box_outliers(table: Table, boxes: list[_Box], t: BoxStats) -> Table:
    names = None if t.key is None else table.labels(t.key)
    rows = []
    for center, (level, members, box) in enumerate(boxes):
        outliers = [(value, row) for value, row in members if not box.lo <= value <= box.hi]
        rows += [(level, float(center), value, name) for value, name, _ in _named(level, outliers, names)]
    return Table.from_rows({"level": "str", "center": "f64", "value": "f64", "source_key": "str"}, rows)


_GOLDEN = (math.sqrt(5) - 1) / 2


def _run_sina(table: Table, t: Sina, log: bool) -> Table:
    names = None if t.key is None else table.labels(t.key)
    rows = []
    for center, (level, members) in enumerate(_level_groups(table, t).items()):
        named = _named(level, members, names)
        values = [math.log10(value) if log and named[0][0] > 0.0 else value for value, *_ in named]
        widths = stats.relative_density(values, t.value, bandwidth=t.bandwidth)
        for i, ((value, name, row), width) in enumerate(zip(named, widths, strict=True)):
            # Steps of the golden ratio fill the width evenly, and neighbors land far apart.
            side = 2 * ((0.5 + i * _GOLDEN) % 1) - 1
            rows.append((level, stats.normalize_zero(center + t.halfwidth * width * side), value, name, row))
    return Table.from_rows({"level": "str", "place": "f64", "value": "f64", "source_key": "str", "row": "i64"}, rows)
