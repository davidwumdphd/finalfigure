"""Choose the scales and the plot frame a figure leaves out.

One rule serves every chart. Each layer reports how far its ink reaches along an
axis, an unset scale fits all of it, and the margins fit the text around the plot.
``_validate`` then checks the finished drawing once.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import replace
from itertools import pairwise
from typing import NamedTuple

from finalfigure import guides
from finalfigure.fonts import FaceSet
from finalfigure.geom import RGB, Path, Rect, Stroke, _placed_items
from finalfigure.ink import MITER_LIMIT, corners, glyph_run_ink, path_ink, text_boxes
from finalfigure.layout import PanelRequest, bottom_band, left_band, place_panel
from finalfigure.resolve.pipeline import (
    _MAX_PASSES,
    _TOL,
    ResolvedFigure,
    ResolvedLayer,
    _declared_frame,
)
from finalfigure.resolve.style import axis_theme
from finalfigure.scales.autorange import Extreme, autorange
from finalfigure.scales.calendar import date_ticks, day_number, day_text
from finalfigure.scales.continuous import ContinuousScale
from finalfigure.scales.ticks import log_ticks, nice_log, power_texts, tick_texts
from finalfigure.spec.data import Column, Table
from finalfigure.spec.nodes import (
    BandScale,
    CategoricalScale,
    BoxStats,
    DeclaredPanel,
    Density,
    Figure,
    LinearScale,
    LogScale,
    Point,
    SequentialScale,
    TemporalScale,
)
from finalfigure.spec.properties import HasProps
from finalfigure.stats import merged
from finalfigure.text import line_height, measure_pt
from finalfigure.theme import ResolvedTheme

from ._chrome import (
    _axes_suppressed,
    _label_angle,
    _legend_levels,
    _legend_orient,
    _legend_suppressed,
    _legend_theme,
    _legend_title,
    _legend_title_size,
    _tick_theme,
    _x_label_flush,
    _y_axis_theme,
)
from ._arrange import identities, neighbors, same_rows, slack, spread, spread_dots, spread_fields, spread_rooms
from ._layers import drawn_rows, stepped
from ._marks import CARTESIAN_MARKS, Plot, bar_outline, dot_reach, outline_width
from ._risk import risk_room
from ._scales import _x_scale_and_ticks, _y_scale_and_ticks, axis_number, check_scale, position_scale, runs_backward

_PASSES = 6
_TICK_COUNT = 5
_TICK_LABEL_GAP_EM = 0.3
LEGEND_DX = 14.0
LEGEND_TITLE_DY = 8.0
LEGEND_ROW_DY = 13.0  # from the top of a row of names to the plot
_MIN_PANEL_PT = 36.0
_CLEARANCE_PT = 4.0  # between the axis line and a dot or interval at the end of the axis
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?")
NUMBER_SCALES = LinearScale, LogScale, TemporalScale
_NUMBER = re.compile(r"\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?\s*")


def needs_inference(fig: Figure) -> bool:
    """Whether the figure leaves out its frame, a position scale, or part of one."""
    scales = fig.scales
    return fig.layout is None or any(
        scales.get(axis) is None
        or (isinstance(scales[axis], NUMBER_SCALES)
            and None in (scales[axis].domain, scales[axis].ticks, scales[axis].tick_labels))
        for axis in ("x", "y")
    )


def is_reference_scatter(fig: Figure) -> bool:
    """The one shape that keeps the frozen labeled-scatter drawing: plain points
    whose x and y scales declare a tick count and nothing else, with axis titles as
    the only guide setting."""
    layers = fig.layers
    scales = fig.scales
    if len(layers) != 1 or fig.layout is not None:
        return False
    mark = layers[0].mark
    return (
        isinstance(mark, Point) and _only_set(mark, "r") and not layers[0].transforms and "dodge" not in layers[0].channels
        and all(
            isinstance(scales.get(axis), LinearScale) and _only_set(scales[axis], "nice_count")
            and scales[axis].nice_count in (None, 5)
            for axis in ("x", "y")
        )
        and not isinstance(scales.get("color"), SequentialScale)
        and all(
            guide.channel != "none" and _only_set(
                guide, "kind", "channel", *(("title",) if guide.kind == "axis" else ()))
            for guide in fig.guides
        )
    )


def _only_set(node: HasProps, *names: str) -> bool:
    """Whether every property outside ``names`` is at its default."""
    return node.changed().keys() <= {*names}


# --- data range -------------------------------------------------------------

def layer_columns(layer: ResolvedLayer, table: Table, channel: str) -> list[Column]:
    names = (layer.x_field, layer.x2_field) if channel == "x" else (layer.y_field, layer.y2_field)
    return [table.column(name) for name in names if name is not None]


def _constants(layer: ResolvedLayer, channel: str) -> list[object]:
    pair = (layer.x_const, layer.x2_const) if channel == "x" else (layer.y_const, layer.y2_const)
    return [value for value in pair if value is not None]


def _numbers(column: Column, rows: Iterable[int], channel: str) -> list[float]:
    try:
        values = [float(column.values[i]) for i in rows]
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError(f"the {channel} scale needs numbers, but column {column.name!r} has other values") from exc
    if not all(map(math.isfinite, values)):
        raise ValueError(f"{channel} column {column.name!r} must contain only finite numbers")
    return values


def axis_numbers(spec: object, column: Column, rows: Iterable[int], channel: str) -> list[float]:
    """The values as an axis places them: dates as day numbers, and log10 on a log axis."""
    if isinstance(spec, TemporalScale):
        return [day_number(column.values[i]) for i in rows]
    values = _numbers(column, rows, channel)
    return [axis_number(spec, value) for value in values] if isinstance(spec, LogScale) else values


def axis_spec(fig: Figure, ir1: ResolvedFigure, table: Table, channel: str) -> object:
    """An axis's scale: the figure's own, or the kind its data asks for."""
    return fig.scales.get(channel) or _unset_scale(ir1, table, channel) or LinearScale()


def axis_places(
    fig: Figure, ir1: ResolvedFigure, table: Table, layer: ResolvedLayer, channel: str, field: str,
) -> dict[int, object]:
    """Where the rows a layer draws are on an axis, from the column ``field``: a category, or a
    number. The text "1.0" and "1" are two categories but one number."""
    source = layer.rows(table)
    rows, column = drawn_rows(layer, source, ir1.color), source.column(field)
    spec = axis_spec(fig, ir1, table, channel)
    if not isinstance(spec, (*NUMBER_SCALES, TemporalScale)):
        return {i: str(column.values[i]) for i in rows}
    numbers = axis_numbers(spec, column, rows, channel)
    one = merged(numbers)
    return {i: one[number] for i, number in zip(rows, numbers, strict=True)}


def mark_pad(
    layer: ResolvedLayer, table: Table, ir1: ResolvedFigure,
    scales: dict[str, object], width: float, height: float, panels: Sequence[object] | None = None,
) -> float:
    """The room this layer needs past its data positions, in points."""
    if layer.mark_kind == "point":
        radius = max([layer.r, *(r for _, r in layer.series_r)])
        if layer.shape:
            stroke = outline_width(layer, ir1.theme, radius)
            path = guides.path_symbol("", layer.shape, radius, None, Stroke(RGB(0, 0, 0), stroke) if stroke else None).path
            box = path_ink(path)
            return _CLEARANCE_PT + max(-box.x0, -box.y0, box.x1, box.y1)
        return _CLEARANCE_PT + dot_reach(layer, ir1.theme)
    if layer.mark_kind == "arc":
        return layer.r + layer.stroke_width / 2.0
    if layer.mark_kind == "line":
        corners = _line_corners(layer, table, ir1.color, scales, width, height, panels)
        return max((reach for _, _, reach in corners), default=layer.width / 2.0)
    if layer.mark_kind == "segment":
        return _CLEARANCE_PT + max(layer.width, layer.cap) / 2.0
    return 0.0 if layer.mark_kind in ("area", "bar") else layer.width / 2.0


def _spread_room(
    layer: ResolvedLayer, reach: dict[int, float], shared: Table, ir1: ResolvedFigure,
    scales: dict[str, object], width: float, height: float,
) -> float:
    """How far spread dots move along a number axis."""
    if not reach or any(isinstance(scales.get(channel), BandScale) for channel in ("x", "y")):
        return 0.0
    table, rows = layer.rows(shared), sorted(reach)
    axis = layer.spread
    other, along, across = ("y", width, height) if axis == "x" else ("x", height, width)
    group, reading = spread_fields(layer)
    values = _project(scales, other, table.column(reading), rows, across)
    column = table.column(group)
    near = replace(column, values=(*(column.values[i] for i in rows), *neighbors(layer, ir1.layers, shared, ir1.color)))
    spots = _project(scales, axis, near, list(range(len(near.values))), along)
    at = spots[:len(rows)]
    radii = [reach[i] for i in rows]
    limits = [(free, free) for free in map(slack, spread_rooms(at, spots), radii)]
    return max(map(abs, spread(at, values, identities(layer, table, rows), radii, limits)), default=0.0)


def _project(
    scales: dict[str, object], channel: str, column: Column, rows: list[int], length: float,
) -> list[float]:
    """The distance of each value from the low end of an axis, before or after it has a range."""
    spec = scales.get(channel)
    if spec is None or isinstance(spec, NUMBER_SCALES) and spec.domain is None:
        values = axis_numbers(spec, column, rows, channel)
        lo, hi = min(values), max(values)
        return [(value - lo) * (length / ((hi - lo) or math.inf)) for value in values]
    place = position_scale(spec, 0.0, length)
    return [place(column.values[i]) for i in rows]


def _line_corners(
    layer: ResolvedLayer, table: Table, color: dict,
    scales: dict[str, object], width: float, height: float, panels: Sequence[object] | None = None,
) -> list[tuple[float, float, float]]:
    """Each point of a line layer, measured from the low end of both axes, and how far the
    stroke reaches around it. ``panels`` names the facet panel of each row."""
    rows = drawn_rows(layer, table, color)
    if not rows:
        return []
    x_column, y_column = table.column(layer.x_field), table.column(layer.y_field)
    xs = _project(scales, "x", x_column, rows, width)
    ys = _project(scales, "y", y_column, rows, height)
    order = table.column(layer.order_field).values if layer.order_field else (0,) * table.n
    sideways = layer.orient == "h"
    names = table.column(layer.color_field).values if layer.color_field else ("series",) * table.n
    split = table.column(layer.detail_field).values if layer.detail_field else names
    widths = dict(layer.series_width)
    paths: dict[tuple[object, str], list[tuple[float, float, object, float, float]]] = {}
    for i, x, y in zip(rows, xs, ys, strict=True):
        path = panels[i] if panels is not None else None, str(split[i])
        # The same order as the drawing's, so that equal order values cannot change the corners.
        paths.setdefault(path, []).append(
            (order[i], x, y_column.values[i], y, widths.get(str(names[i]), layer.width)))
    corners = []
    for path in paths.values():
        path.sort(key=lambda corner: (corner[0], corner[3]) if sideways else corner[:3])
        points = [(x, y) for _, x, _, y, _ in path]
        if layer.step:
            points = stepped(points, backward=layer.order_field is None and runs_backward(scales.get("x")))
        corners += [(x, y, reach) for (x, y), reach in zip(points, _join_reach(points, path[0][4]))]
    return corners


def _join_reach(points: list[tuple[float, float]], width: float) -> list[float]:
    """How far a line's ink reaches around each point. A corner cut at the miter limit
    counts as uncut, because a small change of the scale can turn one into the other."""
    reach = [width / 2.0] * len(points)
    for i, (a, b, c) in enumerate(zip(points, points[1:], points[2:]), 1):
        incoming, outgoing = (b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1])
        lengths = math.hypot(*incoming) * math.hypot(*outgoing)
        if lengths:
            cosine = (incoming[0] * outgoing[0] + incoming[1] * outgoing[1]) / lengths
            sharpness = math.sqrt(max(0.0, (1.0 + cosine) / 2.0))
            reach[i] = width / 2.0 / max(sharpness, 1.0 / MITER_LIMIT)
    return reach


def bar_unit(ir1: ResolvedFigure, table: Table, spec: object) -> float:
    """The width of bars without a size on a number or date axis: one unit or day, or the
    distance between the two closest bars if that is less, so that none hides another."""
    bars = [layer for layer in ir1.layers if layer.mark_kind == "bar" and not layer.bar_size and layer.orient != "h"]
    if bars and isinstance(spec, LogScale):
        raise ValueError("bars on a log x axis need a width in points, as in ff.bar(size=8)")
    places = merged(value for layer in bars for rows in [layer.rows(table)]
                    for value in axis_numbers(spec, rows.column(layer.x_field), drawn_rows(layer, rows, ir1.color), "x"))
    return min([1.0, *(b - a for a, b in pairwise(sorted(set(places.values()))))])


def _reach(
    layer: ResolvedLayer, table: Table, channel: str, pad: float, ir1: ResolvedFigure, whisker: bool,
    spec: object, unit: float,
) -> tuple[list[Extreme], list[Extreme]]:
    """What the axis must fit: extremes to round out to whole ticks, then ones to
    clear after rounding (a bar's outline should not push the axis to a new tick)."""
    def at(value: object, pad: float) -> Extreme:
        return Extreme(axis_number(spec, value), pad)

    kind = layer.mark_kind
    if kind == "text" and not layer.text_field:
        return [], []
    if kind in ("rule", "sig_bracket"):
        values = _constants(layer, channel)
        if not isinstance(spec, TemporalScale) and (
                label := next((value for value in values if isinstance(value, str) and not _NUMBER.fullmatch(value)), None)):
            raise ValueError(f"{kind} is at {label!r}, but no data sets the {channel} categories; "
                             f"declare the {channel} scale with ff.band(...)")
        hooks = []
        if kind == "sig_bracket" and layer.hook_unit == "data" and len(values) == 1:
            hooks.append(at(values[0] - layer.hook, 0.0))
        return [at(value, pad) for value in values], hooks
    # A segment has flat ends, so its stroke widens only the axis it is placed on.
    # A whisker keeps the room, which holds it off the axis line.
    if kind == "segment" and not whisker and (layer.x2_field if channel == "x" else layer.y2_field) is not None:
        pad = layer.width / 2.0 if layer.cap else 0.0
    values = [
        value for column in layer_columns(layer, table, channel)
        for value in axis_numbers(spec, column, drawn_rows(layer, table, ir1.color), channel)
    ]
    extremes = [Extreme(value, pad) for value in values]
    across = kind == "bar" and channel == ("x" if layer.orient == "h" else "y")
    from_baseline = across or kind == "area" and channel == "y" and layer.x2_field is None and layer.y2_field is None
    if from_baseline and isinstance(spec, LogScale) and layer.baseline <= 0:
        raise ValueError(f"a log axis has no zero for the {kind} to start from; draw points or a line, "
                         f"or set the {kind}'s baseline above zero")
    if kind == "bar":
        if not across:
            half = bar_outline(layer, ir1.theme) / 2.0 + layer.bar_size / 2.0
            side = 0.0 if layer.bar_size else unit / 2.0
            return [Extreme(value + shift, half) for value in values for shift in (-side, side)], []
        extremes.append(at(layer.baseline, 0.0))
        return extremes, [Extreme(value, bar_outline(layer, ir1.theme) / 2.0) for value in values]
    if from_baseline:
        extremes.append(at(layer.baseline, 0.0))
    return extremes, []


def _unset_scale(ir1: ResolvedFigure, table: Table, channel: str) -> BandScale | TemporalScale | None:
    """The scale of an undeclared axis that holds groups or dates, or None when it is numeric.
    A bar's base axis always holds groups, and so does a categorical column. Numbers stored as
    text are numbers, unless an interval is drawn at them and at other text."""
    data = [layer for layer in ir1.layers if layer.x_field is not None and layer.mark_kind != "text"]
    bars = [layer for layer in data if layer.mark_kind == "bar"]
    columns: list[Column] = []
    seen: set[str] = set()
    for layer in data:
        source = layer.rows(table)
        for column in layer_columns(layer, source, channel):
            columns.append(column)
            seen.update(str(column.values[i]) for i in drawn_rows(layer, source, ir1.color))
    if bars:
        if channel != ("y" if bars[0].orient == "h" else "x"):
            return None
    elif seen and any(seen <= set(column.levels) for column in columns) and not any(layer.fitted for layer in data):
        pass
    elif not any(column.dtype == "str" for column in columns):
        return None
    else:
        dates = [label for label in seen if _ISO_DATE.fullmatch(label)]
        numbers = [label for label in seen if _NUMBER.fullmatch(label)]
        if len(dates) == len(seen):
            return TemporalScale()
        if len(numbers) == len(seen):
            return None
        # An interval's groups can be "5", "12" and "All". Its two ends, and a line, need numbers.
        ends = [layer.x2_field if channel == "x" else layer.y2_field for layer in data if layer.mark_kind == "segment"]
        joined = any(layer.mark_kind in ("line", "area") for layer in data)
        if dates or numbers and (joined or not ends or any(ends)):
            text = min(seen - set(dates or numbers))
            mixed = next(column for column in columns if text in map(str, column.values))
            raise ValueError(
                f"{channel} column {mixed.name!r} mixes {'dates' if dates else 'numbers'} with text such as "
                f"{text!r}; fix the data, or declare "
                f"the {channel} scale with ff.band(...) to draw every value as a category"
            )
    # A column with an author's order for every group wins, then text over numbers.
    column = min(columns, key=lambda column: (not seen <= set(column.levels), column.dtype != "str"))
    return BandScale(levels=column.in_order(seen))


# --- scales -----------------------------------------------------------------

def _tick_label_size(
    fig: Figure, theme: ResolvedTheme, channel: str, font: bytes,
) -> Callable[[str], float] | None:
    """How much of an axis one tick label takes, with the space it needs around it."""
    if _axes_suppressed(fig):
        return None
    size = theme.label_size_pt
    if channel == "y":
        return lambda _label: size
    return lambda label: measure_pt(font, label, size) + _TICK_LABEL_GAP_EM * size


def _tick_choices(
    scale: LinearScale | LogScale | TemporalScale, low: float, high: float, count: int, hours: bool,
) -> list[tuple[Sequence[object], Sequence[str], Sequence[float] | None]]:
    """Ticks, labels and minor ticks for an axis, most first. Two ticks are the fewest that
    show a scale."""
    if isinstance(scale, TemporalScale):
        choices = [(*found, None) for found in date_ticks(low, high, hours=hours)]
    elif isinstance(scale, LogScale):
        choices = [(found, power_texts(found) or tick_texts(found), rest) for found, rest in log_ticks(low, high)]
    else:
        axis = ContinuousScale(domain=(low, high))
        counts = range(count, 0, -1) if scale.nice_count is None else [count]
        choices = [(found, tick_texts(found), None) for found in map(axis.ticks, counts)]
        return choices[:1] + [choice for choice in choices[1:] if len(choice[0]) > 1]
    return [choice for choice in choices if len(choice[0]) > 1]


def fit_axis(
    scale: LinearScale | LogScale | TemporalScale, channel: str, panel_len: float,
    extremes: list[Extreme], after_rounding: list[Extreme],
    label_size: Callable[[str], float] | None,
) -> LinearScale | LogScale | TemporalScale:
    """``scale`` with its missing range, ticks and labels. The extremes are in axis numbers."""
    linear, dates = isinstance(scale, LinearScale), isinstance(scale, TemporalScale)
    count = round(scale.nice_count) if linear and scale.nice_count is not None else _TICK_COUNT
    if count < 1:
        raise ValueError(f"linear nice_count must be positive, got {scale.nice_count!r}")
    if scale.domain is not None:
        low, high = (axis_number(scale, end) for end in scale.domain)
        if linear and low == high:
            raise ValueError(f"the {channel} domain needs two different ends, got {list(scale.domain)}")
        if not linear:
            low, high = sorted((low, high))
    elif not extremes:
        raise ValueError(f"nothing sets the {channel} axis range; declare the {channel} scale")
    else:
        try:
            # Round the data alone. With the marks' own room included, a dot at week 0 would
            # start the axis a whole tick lower.
            ends = autorange([Extreme(extreme.val, 0.0) for extreme in extremes], panel_len)
            if not dates:
                ends = ContinuousScale(domain=ends).nice(count).domain if linear else nice_log(*ends)
            low, high = autorange([*(Extreme(float(end), 0.0) for end in ends), *extremes, *after_rounding], panel_len)
            if not all(map(math.isfinite, (low, high))):
                raise OverflowError
        except (AssertionError, OverflowError, ValueError, ZeroDivisionError) as exc:
            raise ValueError(
                f"the {channel} axis cannot represent values at this magnitude; "
                "declare an explicit finite domain and ticks"
            ) from exc

    def fits(ticks: Sequence[object], labels: Sequence[str]) -> bool:
        spots = [axis_number(scale, tick) for tick in ticks]
        sizes = [label_size(label) if label_size else 0.0 for label in labels]
        return all(abs(b - a) / abs(high - low) * panel_len >= (p + q) / 2.0
                   for a, b, p, q in zip(spots, spots[1:], sizes, sizes[1:]))

    ticks, labels, minor = scale.ticks, scale.tick_labels, getattr(scale, "minor_ticks", None)
    if ticks is None:
        hours = dates and high - low < 7.0 and any(at % 1 for at in [extreme.val for extreme in extremes] or (low, high))
        choices = _tick_choices(scale, low, high, count, hours)
        if not choices:
            raise ValueError(f"no round {'dates' if dates else 'numbers'} fit the {channel} axis; set its ticks")
        ticks, labels, rest = next((c for c in choices if fits(c[0], c[1])), choices[-1])
        minor = rest if minor is None else minor
    elif labels is None:
        labels = list(map(str, ticks)) if dates else not linear and power_texts(ticks) or tick_texts(ticks)

    domain = scale.domain
    if domain is None:
        domain = [low, high] if linear else [day_text(low), day_text(high)] if dates else [10.0**low, 10.0**high]
        if scale.ticks is None and not linear:  # rounding must not leave a tick just outside
            domain = [min(domain[0], *ticks, *(minor or ())), max(domain[1], *ticks, *(minor or ()))]
    fitted = scale.clone(domain=domain, ticks=ticks, tick_labels=labels,
                         **({"minor_ticks": minor} if isinstance(scale, LogScale) else {}))
    check_scale(fitted, channel)
    return fitted


def _unset_scales(fig: Figure, ir1: ResolvedFigure, table: Table) -> dict[str, BandScale | TemporalScale]:
    """A scale for each axis that has none and holds groups or dates."""
    found = {}
    for channel in ("x", "y"):
        spec = fig.scales.get(channel)
        if isinstance(spec, (CategoricalScale, SequentialScale)):
            raise ValueError(
                f"the {channel} axis cannot use ff.{spec.kind_tag}, which sets colors; use ff.band(...), "
                "with one bar per category, or ff.linear(...)"
            )
        if spec is None:
            spec = found[channel] = axis_spec(fig, ir1, table, channel)
        if isinstance(spec, BandScale):
            if any(layer.fitted for layer in ir1.layers):
                raise ValueError(f"a fitted curve needs numbers on its {channel} axis, not categories; "
                                 f"use {channel}=ff.linear() in place of ff.band(...)")
            check_scale(spec, channel)
    return found


def infer_scales(
    fig: Figure, ir1: ResolvedFigure, table: Table, faces: FaceSet,
    width: float, height: float, pads: Iterable[tuple[float, float]],
) -> Figure:
    """``fig`` with every incomplete number scale fitted to all of its layers. ``pads`` says
    how far each layer reaches past its data, on x and on y."""
    scales = dict(fig.scales)
    theme = axis_theme(ir1.theme)
    for channel, length in (("x", width), ("y", height)):
        spec = scales.get(channel) or LinearScale()
        if not isinstance(spec, NUMBER_SCALES):
            continue
        extremes: list[Extreme] = []
        after: list[Extreme] = []
        if spec.domain is None:
            unit = bar_unit(ir1, table, spec) if channel == "x" else 0.0
            for authored, layer, pad in zip(fig.layers, ir1.layers, pads, strict=True):
                whisker = any(isinstance(t, BoxStats) for t in authored.transforms)
                first, second = _reach(layer, layer.rows(table), channel, pad[channel == "y"], ir1, whisker, spec, unit)
                extremes += first
                after += second
                if getattr(layer, f"{channel}_field") == "density" and any(
                    isinstance(t, Density) and t.output == "density" for t in authored.transforms
                ):
                    extremes.append(Extreme(0.0, 0.0))
        axis = _y_axis_theme(fig, theme) if channel == "y" else theme
        scales[channel] = fit_axis(
            spec, channel, length, extremes, after, _tick_label_size(fig, axis, channel, faces.regular))
    return fig.clone(scales=scales)


# --- frame ------------------------------------------------------------------

def _axis_labels(scale: object) -> tuple[str, ...]:
    return tuple(map(str, scale.levels if isinstance(scale, BandScale) else scale.tick_labels))


def _end_overhang(fig: Figure, theme: ResolvedTheme, inter: bytes) -> tuple[float, float]:
    """How far multi-line labels on the two end y ticks reach past the plot."""
    scale = fig.scales["y"]
    above = below = 0.0
    if not isinstance(scale, BandScale):
        for tick, label in zip(scale.ticks, scale.tick_labels, strict=True):
            if "\n" in label and tick in scale.domain:
                _, top, bottom = guides._y_label_metrics(label.split("\n"), inter, theme)
                if tick == scale.domain[1]:
                    above = -top
                else:
                    below = bottom
    return above, below


class _Size(NamedTuple):
    w: float
    h: float


def legend_row(fig: Figure, ir1: ResolvedFigure, inter: bytes) -> tuple[str, float] | None:
    """The title and width of the legend, when its names go in one row above the plot."""
    orient, theme = _legend_orient(fig), _legend_theme(fig, ir1.theme)
    framed = isinstance(fig.layout, DeclaredPanel)  # its margins were chosen for a list at the right
    wanted = orient == "top" or (not orient and theme.legend_row and not framed)
    if not wanted or not ir1.sorted_orgs or _legend_suppressed(fig):
        return None
    title = _legend_title(fig, "")
    widths = [guides.legend_entry_width(inter, level, theme) for level in _legend_levels(fig, ir1)]
    if title:
        widths.append(measure_pt(inter, title, _legend_title_size(fig, guides.legend_text_size(theme))))
    width = sum(widths) + guides.LEGEND_ENTRY_GAP * (len(widths) - 1)
    room = ir1.width_pt - 2.0 * theme.page_margin_pt
    if width <= room:
        return title, width
    if orient:
        raise ValueError(f"the legend needs {width:.0f}pt in one row and the page has {room:.0f}pt; "
                         "enlarge the figure or use orient='right'")
    return None


def _legend_blocks(
    fig: Figure, ir1: ResolvedFigure, inter: bytes,
) -> tuple[_Size | None, float]:
    """The right-hand legend or colorbar size, and the height that its title, or a legend in a
    row, needs above the plot."""
    theme = _legend_theme(fig, ir1.theme)
    size = guides.legend_text_size(theme)
    title_size = _legend_title_size(fig, size)
    layer = next((layer for layer in ir1.layers if layer.color_field is not None), None)
    if layer is None or _legend_suppressed(fig):
        return None, 0.0
    title = _legend_title(fig, ir1.color_field)
    color = fig.scales.get("color")
    if isinstance(color, SequentialScale):
        def ink(text: str, size: float = size) -> tuple[float, float]:
            box = glyph_run_ink(guides.ir_glyphrun(inter, text, size, "label", theme.ink), inter)
            return -box.y0, box.x1

        left = guides._COLORBAR_WIDTH + guides._COLORBAR_TICK_LEN
        reach = [left + 0.5]
        above = [0.0]
        for label in color.tick_labels:
            up, right = ink(str(label))
            reach.append(left + guides._COLORBAR_TICK_GAP + right)
            above.append(up - guides._ascent(inter, size) * 0.5)
        if title:
            up, right = ink(title, title_size)
            reach.append(right)
            above.append(up + guides._COLORBAR_TITLE_DY)
        return _Size(max(reach), 0.0), max(above)
    if _legend_orient(fig).endswith("-grid"):
        raise ValueError("top-grid and bottom-grid legends need a frame; declare Figure.frame(...)")
    if not ir1.sorted_orgs:
        return None, 0.0
    if legend_row(fig, ir1, inter):
        return None, LEGEND_ROW_DY
    levels = _legend_levels(fig, ir1)
    row = line_height(inter, size) + theme.legend_row_extra_pt
    width = max(guides.legend_entry_width(inter, level, theme) for level in levels)
    if title:
        width = max(width, measure_pt(inter, title, title_size))
    legend = _Size(width, len(levels) * row)
    above_plot = title_size + LEGEND_TITLE_DY if title else 0.0
    room = ir1.height_pt - 2.0 * theme.page_margin_pt - above_plot
    if legend.h > room:
        raise ValueError(
            f"the legend has {len(levels)} rows and does not fit the page; "
            "enlarge the figure, suppress the legend, or declare a frame"
        )
    return legend, above_plot


def x_label_reach(fig: Figure, theme: ResolvedTheme, faces: FaceSet, panel: Rect) -> tuple[float, float]:
    """How far the ink of the x tick labels extends past the plot's left and right edges."""
    ends = list(_x_label_ends(fig, theme, faces, panel))
    return (max((panel.x - x0 for x0, _ in ends), default=0.0),
            max((x1 - panel.x - panel.w for _, x1 in ends), default=0.0))


def _x_label_ends(fig: Figure, theme: ResolvedTheme, faces: FaceSet, panel: Rect) -> Iterator[tuple[float, float]]:
    if _axes_suppressed(fig):
        return
    _, positions, labels, band = _x_scale_and_ticks(fig, panel)
    inter, angle = faces.regular, _label_angle(fig, "x")
    for x, label in zip(positions, labels, strict=True):
        if band is not None and angle:
            turned, _ = guides._rotated_label(label, (x, 0.0), -angle, inter, theme, "axis")
            for _, corners in text_boxes(turned, faces):
                yield min(at for at, _ in corners), max(at for at, _ in corners)
        else:
            ink = glyph_run_ink(guides.ir_glyphrun(inter, label, theme.label_size_pt, "label", theme.ink), inter)
            left = guides._x_label_left(
                panel, x, measure_pt(inter, label, theme.label_size_pt), _x_label_flush(fig))
            yield left + ink.x0, left + ink.x1


def row_text_width(
    layer: ResolvedLayer, table: Table, faces: FaceSet, size: float, rows: Iterable[int] | None = None,
) -> float:
    column = table.column(layer.text_field, printed=True)
    if layer.text_format and column.dtype == "str":
        raise ValueError(f"text format {layer.text_format!r} needs numbers, but column {column.name!r} holds text")
    font = faces.at(layer.text_weight)
    values = column.values if rows is None else (column.values[i] for i in rows)
    return max((measure_pt(font, format(value, layer.text_format), size) for value in values), default=0.0)


def position_columns(
    ir1: ResolvedFigure, table: Table, faces: FaceSet, *, faceted: bool = False,
) -> tuple[ResolvedFigure, float, float]:
    """Measure once across all rows so sparse panels share the same column positions."""
    margin = max(6., ir1.theme.label_size_pt * 0.7)
    right = margin
    layers = []
    for layer in ir1.layers:
        if layer.text_field and layer.x_const is None and layer.x_field is None:
            source = layer.rows(table)
            rows = None if faceted else drawn_rows(layer, source, ir1.color)
            width = row_text_width(layer, source, faces, layer.text_size or ir1.theme.label_size_pt, rows)
            offset = right + 3.0 + layer.dx
            layer = replace(layer, dx=offset - guides.align_dx(layer.align, width))
            right = offset + width + margin
        layers.append(layer)
    return replace(ir1, layers=tuple(layers)), margin, right


def overhang(
    fig: Figure, ir1: ResolvedFigure, table: Table, faces: FaceSet, panel: Rect,
) -> tuple[float, float, float]:
    """Right and top reach, and space before a side legend for columns and offset brackets."""
    right = top = legend_dx = 0.0
    if any(layer.mark_kind in ("text", "sig_bracket") for layer in ir1.layers):
        plot = Plot(ir1, panel, _x_scale_and_ticks(fig, panel)[0], _y_scale_and_ticks(fig, panel)[0], faces)
        for layer in ir1.layers:
            if layer.mark_kind in ("text", "sig_bracket"):
                group = CARTESIAN_MARKS[layer.mark_kind](layer, layer.rows(table), plot)
                boxes = [box for _, box in text_boxes(group, faces)]
                if layer.physical_bracket:
                    boxes.extend(corners(t, path_ink(item)) for item, t, _, _ in _placed_items(group)
                                 if isinstance(item, Path))
                for box in boxes:
                    end = max(x for x, _ in box) - panel.x - panel.w
                    if layer.text_field or layer.physical_bracket:
                        legend_dx = max(legend_dx, end)
                    right = max(right, end)
                    top = max(top, panel.y - min(y for _, y in box))
    return right, top, legend_dx


def infer_frame(
    fig: Figure, ir1: ResolvedFigure, table: Table, faces: FaceSet, request: PanelRequest | None = None,
    label_reach: tuple[float, float] | None = None,
) -> Rect:
    """The largest plot whose axes, legend and overhanging text stay on the page. Facets pass
    ``label_reach``, because their x tick labels belong to panels inside the plot."""
    inter, theme = faces.regular, ir1.theme
    margin = theme.page_margin_pt
    y_band = above = below = 0.0
    if not _axes_suppressed(fig):
        y_theme = _y_axis_theme(fig, theme)
        y_band = left_band(inter, _axis_labels(fig.scales["y"]), y_theme)
        angle = _label_angle(fig, "x") if isinstance(fig.scales["x"], BandScale) else 0.0
        x_band = bottom_band(inter, _axis_labels(fig.scales["x"]), _tick_theme(fig, theme, "x"), angle)
        # End labels can use the page margin and the space beside the x axis.
        above, below = _end_overhang(fig, y_theme, inter)
        above, below = max(0.0, above - margin), max(x_band, below - margin)
    risk_left, risk_height = risk_room(fig, ir1, table, inter)
    y_band, below = max(y_band, risk_left), below + risk_height
    legend, legend_above = _legend_blocks(fig, ir1, inter)
    beside = legend.w + LEGEND_DX if legend is not None else 0.0
    left = right = top = 0.0
    for _ in range(_MAX_PASSES):
        panel = place_panel(
            ir1.width_pt, ir1.height_pt, margin, lambda _: max(y_band, left), right=max(beside, right),
            top=above + max(legend_above, top), bottom=below,
            legend_h=legend.h if legend is not None and beside >= right else 0.0, request=request,
        )
        text_right, text_top, legend_dx = overhang(fig, ir1, table, faces, panel)
        if legend is not None:
            text_right = max(text_right, legend_dx + beside)
        if text_top and legend is None:
            text_top += legend_above  # a row of names goes above the text
        # End tick labels may use the page margin, less the _TOL that this loop stops within.
        label_left, label_right = (
            reach - margin + _TOL for reach in label_reach or x_label_reach(fig, theme, faces, panel))
        reach = label_left, max(text_right, label_right), text_top
        room = panel.x - margin, ir1.width_pt - margin - panel.x - panel.w, panel.y - margin - above
        short = [more > free + _TOL for more, free in zip(reach, room)]
        if not any(short):
            break
        left, right, top = (
            max(more, given) if lacking else given
            for more, given, lacking in zip(reach, (left, right, top), short))
    if panel.w < _MIN_PANEL_PT or panel.h < _MIN_PANEL_PT:
        raise ValueError(
            f"the plot would be only {panel.w:.1f}x{panel.h:.1f}pt; enlarge the figure, "
            "shorten or suppress the legend or labels, or declare a frame"
        )
    return panel


def _lines_fit(
    fig: Figure, figure: Figure, ir1: ResolvedFigure, table: Table, panel: Rect, panels: Sequence[object] | None = None,
) -> bool:
    """Whether every line, with its corners, is inside the plot on the axes fitted for it."""
    fitted = [getattr(fig.scales.get(channel), "domain", None) is None
              and isinstance(figure.scales[channel], NUMBER_SCALES) for channel in ("x", "y")]
    return all(
        reach <= at <= length - reach
        for layer in ir1.layers if layer.mark_kind == "line"
        for x, y, reach in _line_corners(
            layer, layer.rows(table), ir1.color, figure.scales, panel.w, panel.h, panels)
        for at, length, check in ((x, panel.w, fitted[0]), (y, panel.h, fitted[1])) if check
    )


def infer(
    fig: Figure, ir1: ResolvedFigure, table: Table, faces: FaceSet, request: PanelRequest | None = None,
) -> tuple[Figure, Rect]:
    """The figure with complete scales, and its plot rectangle."""
    declared = fig.layout is not None
    if declared:
        panel = _declared_frame(fig, ir1.width_pt, ir1.height_pt)
    else:
        margin = ir1.theme.page_margin_pt
        panel = Rect(margin, margin, ir1.width_pt - 2.0 * margin, ir1.height_pt - 2.0 * margin)
        if panel.w < _MIN_PANEL_PT or panel.h < _MIN_PANEL_PT:
            raise ValueError(f"figure size {ir1.width_pt:.1f}x{ir1.height_pt:.1f}pt is too small for a plot")
    fig = fig.clone(scales={**fig.scales, **_unset_scales(fig, ir1, table)})
    if not needs_inference(fig):
        return infer_scales(fig, ir1, table, faces, panel.w, panel.h, ((0.0, 0.0),) * len(ir1.layers)), panel

    spreads = spread_dots(ir1.layers, table, ir1)

    def pads(scales: dict[str, object]) -> list[tuple[float, float]]:
        found = []
        moves = [(own[0], _spread_room(*own, table, ir1, scales, panel.w, panel.h)) for own in spreads]
        for layer in ir1.layers:
            pad = mark_pad(layer, layer.rows(table), ir1, scales, panel.w, panel.h)
            dx = dy = 0.0
            for dots, move in moves:
                if move and same_rows(layer, dots, table):
                    if dots.spread == "x":
                        dx = max(dx, move)
                    else:
                        dy = max(dy, move)
            found.append((pad + dx, pad + dy))
        return found

    # Tick labels set the margins, the plot size sets the ticks, and both set how far a
    # line's corners reach. Repeat until the plot holds still and its lines fit. The reach
    # can swing between two ranges forever, so after a few passes it may only grow.
    room = pads(fig.scales)
    for step in range(_PASSES):
        figure = infer_scales(fig, ir1, table, faces, panel.w, panel.h, room)
        last = panel
        if not declared:
            panel = infer_frame(figure, ir1, table, faces, request)
        if step > 1 and panel == last and _lines_fit(fig, figure, ir1, table, panel):
            break
        wanted = pads(figure.scales)
        room = wanted if step < 2 else [tuple(map(max, a, b)) for a, b in zip(room, wanted)]
    # Tick labels can still alternate between two margins. The last drawing is safe to keep:
    # its margins fit its own labels, and the finished drawing is checked for sliced marks.
    return figure, panel
