"""The figures under ``fixtures/cartesian``, written with the public ``ff`` calls only.

Pages, frames, ticks and colors come from each figure's frozen reference drawing, so both
sides share one 360 by 220 pt panel.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from pathlib import Path

import _themes  # noqa: F401 - registers the theme
import finalfigure as ff

CARTESIAN = Path(__file__).resolve().parent / "fixtures" / "cartesian"
BLUE, ORANGE, RED = "#4c78a8", "#f58518", "#e45756"
DIAMOND = "M 0 -1 L 1 0 L 0 1 L -1 0 Z"


def _synth(name: str) -> dict:
    return json.loads((CARTESIAN / name / "data" / f"{name}.synth.json").read_text())


def _axis(*ticks: float, domain: tuple[float, float] | None = None, digits: int = 0) -> ff.LinearScale:
    return ff.linear(domain=domain or (ticks[0], ticks[-1]), ticks=ticks, tick_labels=[f"{t:.{digits}f}" for t in ticks])


FRACTION = _axis(0, 0.2, 0.4, 0.6, 0.8, 1, digits=1)
NINE = _axis(0, 3, 6, 9)


def _plot(name: str, x: str, y: str, width: float = 406, left: float = 41, rows: list[dict] | None = None) -> ff.FigureBuilder:
    return (
        ff.Figure(rows or _synth(name)["rows"], id=name)
        .size(width, 267, unit="pt")
        .theme("reference")
        .frame(left=left, right=width - left - 360, top=10, bottom=37)
        .guide(axis="x", title=x)
        .guide(axis="y", title=y)
    )


def _dated(name: str, mark: ff.Line | ff.Point) -> ff.FigureBuilder:
    data = _synth(name)
    rows = [row | {"id": f"{row['series']}/{row['date']}"} for row in data["rows"]]
    return (
        _plot(name, "date", "value", width=478, rows=rows)
        .add(mark, key="id", x="date", y="value", color="series")
        .scale(
            x=ff.temporal(domain=["2024-01-01", "2024-08-01"], tick_labels=["Jan", "Mar", "May", "Jul"],
                          ticks=["2024-01-01", "2024-03-01", "2024-05-01", "2024-07-01"]),
            y=_axis(0.2, 0.4, 0.6, 0.8, 1, digits=1),
            color=ff.categorical("series", levels=data["series"], range=[BLUE, ORANGE, RED]),
        )
        .page_overflow("clip")
    )


def line_threshold() -> ff.FigureBuilder:
    return _dated("line-threshold", ff.line(width=2)).add(
        ff.rule(width=1), y=ff.val(_synth("line-threshold")["target"]))


def color_scatter() -> ff.FigureBuilder:
    ten, hundred = _axis(0, 2, 4, 6, 8, 10), _axis(0, 25, 50, 75, 100)
    return (
        _plot("color-scatter", "x", "y", width=457, left=39)
        .add(ff.point(), key="id", x="x", y="y", color="z")
        .scale(x=ten, y=ten, color=ff.sequential(
            domain=hundred.domain, range=["#440154", "#21918c", "#fde725"],
            ticks=hundred.ticks, tick_labels=hundred.tick_labels))
        .page_overflow("clip")
    )


def _area(name: str) -> ff.FigureBuilder:
    return _plot(name, "x", "value").add(ff.area(fill=BLUE), x="x", y="value").scale(
        x=_axis(0, 2, 4, 6, 8, 10, domain=(0, 11)), y=FRACTION)


def area_threshold() -> ff.FigureBuilder:
    return _area("area-threshold").add(ff.rule(width=1), y=ff.val(_synth("area-threshold")["threshold"]))


def segment_vertical() -> ff.FigureBuilder:
    data = _synth("segment-vertical")
    rows = [row | {"id": f"{row['series']}/{row['x']}"} for row in data["rows"]]
    return (
        _plot("segment-vertical", "x", "value", width=478, rows=rows)
        .add(ff.segment(width=1.25), key="id", x="x", y="ci_lo", y2="ci_hi", color="series")
        .add(ff.point(), key="id", x="x", y="mean", color="series")
        .scale(x=_axis(1, 2, 3, 4, domain=(0, 5)), y=FRACTION,
               color=ff.categorical("series", levels=data["series"], range=[BLUE, ORANGE]))
        .page_overflow("clip")
    )


def log_scatter() -> ff.FigureBuilder:
    ticks = [2, 5, 10, 20, 50, 100, 200, 500]
    return (
        _plot("log-scatter", "cost", "score", width=458)
        .add(ff.line(width=2), key="id", x="x", y="y", color="series")
        .add(ff.point(), key="id", x="x", y="y", color="series")
        .scale(x=ff.log(domain=[2, 900], ticks=ticks, tick_labels=[str(t) for t in ticks]), y=FRACTION,
               color=ff.categorical("series", levels=["A", "B"], range=[BLUE, ORANGE]))
        .page_overflow("clip")
    )


def hist_basic() -> ff.FigureBuilder:
    data = _synth("hist-basic")
    return (
        _plot("hist-basic", "value", "count", width=399, left=33)
        .hist("value", width=data["width"], start=data["start"])
        .scale(x=_axis(0, 0.5, 1, 1.5, 2, 2.5, digits=1), y=_axis(0, 2, 4, 6, 8))
        .page_overflow("clip")
    )


def aggregate_line() -> ff.FigureBuilder:
    return _plot("aggregate-line", "dose", "mean response").add(
        ff.line(width=2, ink=BLUE), ff.aggregate("dose", ["response"], ["mean"]), x="dose", y="mean_response",
    ).scale(x=_axis(1, 2, 3, 4, 5, 6, domain=(0.5, 6.5)), y=FRACTION)


def scatter_regress_band() -> ff.FigureBuilder:
    return _plot("scatter-regress-band", "dose", "response", width=402, left=33).add(
        ff.point(fill="#1a1a1f"), key="id", x="dose", y="response",
    ).regression("dose", "response").scale(x=_axis(*range(8)), y=_axis(0, 2, 4, 6, 8))


def density_line() -> ff.FigureBuilder:
    data = _synth("density-line")
    return _plot("density-line", "value", "density", width=420, left=46).add(
        ff.line(width=2, ink=BLUE), ff.density("value", bandwidth=data["bandwidth"], grid=data["grid"]),
        x="x", y="density",
    ).scale(x=_axis(-1, 0, 1, 2, 3, 4, 5, domain=(-1.1, 5.1)), y=_axis(0, 0.1, 0.2, 0.3, 0.4, 0.5, digits=1))


def smooth_lines() -> ff.FigureBuilder:
    data = _synth("smooth-lines")
    rolling = ff.smooth("rolling", "x", "y", window=data["rolling_window"], key="id")
    loess = ff.smooth("loess", "x", "y", span=data["loess_span"])
    return (
        _plot("smooth-lines", "time", "response", width=420, left=46)
        .add(ff.point(r=3, fill="#1a1a1f"), key="id", x="x", y="y")
        .add(ff.line(width=2, ink=BLUE), rolling, path_id="rolling", x="x", y="smooth")
        .add(ff.line(width=2, ink=ORANGE), loess, path_id="loess", x="x", y="smooth")
        .scale(x=_axis(0, 2, 4, 6, 8, domain=(-0.5, 9.5)), y=NINE)
    )


def boxplot_basic() -> ff.FigureBuilder:
    plot = _plot("boxplot-basic", "group", "value", width=420, left=46).boxplot(
        "value", "group", _synth("boxplot-basic")["levels"], key="id", fill="", stroke_width=0).scale(y=NINE)
    *box, outliers = plot.spec().layers
    return plot._with(layers=[*box, outliers.clone(mark=ff.point())])  # the look that was approved


def violin_basic() -> ff.FigureBuilder:
    data = _synth("violin-basic")
    return _plot("violin-basic", "group", "value", width=420, left=46).violin(
        "value", "group", data["levels"], bandwidth=data["bandwidth"], grid=data["grid"]).scale(y=NINE)


def contour_basic() -> ff.FigureBuilder:
    axis = _axis(-2, 0, 2)
    return (
        _plot("contour-basic", "x", "y")
        .size(360, 300, unit="pt")
        .frame(left=45, right=90, top=25, bottom=45)
        .add(ff.line(width=1.5), ff.contour(x="x", y="y", z="z", levels=[1.5, 2.5]),
             x="x", y="y", color="level", detail="path", order="order", key="contour_key")
        .scale(x=axis, y=axis, color=ff.categorical("level", levels=["1.5", "2.5"], range=[BLUE, ORANGE]))
        .guide(legend="none")
    )


def arc_pie() -> ff.FigureBuilder:
    data = _synth("arc-pie")
    cx, cy, r, width, height = (data[name] for name in ("cx", "cy", "r", "width", "height"))
    rows, start = [], 0.0
    for piece in data["slices"]:
        end = start + piece["share"] * 2 * math.pi
        rows.append(piece | {"cx": cx, "cy": cy, "t0": start, "t1": end})
        start = end
    plot = (
        ff.Figure(rows, id="arc-pie")
        .size(width, height, unit="pt")
        .theme("reference")
        .add(ff.arc(radius=r, stroke_color="#0f172a", stroke_width=1, fill_opacity=0.85),
             key="key", x="cx", y="cy", theta="t0", theta2="t1", color="key")
    )
    for row in rows:
        middle = (row["t0"] + row["t1"]) / 2 - math.pi / 2
        plot = plot.add(ff.text(content=f"{round(row['share'] * 100)}%", align="center", fill="#ffffff", size=12),
                        x=ff.val(cx + r * 0.6 * math.cos(middle)), y=ff.val(cy + r * 0.6 * math.sin(middle) + 3))
    return (
        plot.scale(x=ff.linear(domain=[0, width], ticks=[], tick_labels=[]),
                   y=ff.linear(domain=[height, 0], ticks=[], tick_labels=[]),
                   color=ff.categorical("key", levels=[row["key"] for row in rows], range=[row["fill"] for row in rows]))
        .frame(left=0, right=0, top=0, bottom=0)
        .guide(axis="none")
        .guide(legend="none")
    )


FIGURES: dict[str, Callable[[], ff.FigureBuilder]] = {
    "line-series": lambda: _dated("line-series", ff.line(width=2)),
    "point-series": lambda: _dated("point-series", ff.point()),
    "symbol-gallery": lambda: _dated("symbol-gallery", ff.point(shape=DIAMOND)),
    "line-threshold": line_threshold,
    "color-scatter": color_scatter,
    "area-series": lambda: _area("area-series"),
    "area-threshold": area_threshold,
    "segment-vertical": segment_vertical,
    "log-scatter": log_scatter,
    "arc-pie": arc_pie,
    "hist-basic": hist_basic,
    "aggregate-line": aggregate_line,
    "scatter-regress-band": scatter_regress_band,
    "density-line": density_line,
    "smooth-lines": smooth_lines,
    "boxplot-basic": boxplot_basic,
    "violin-basic": violin_basic,
    "contour-basic": contour_basic,
}
