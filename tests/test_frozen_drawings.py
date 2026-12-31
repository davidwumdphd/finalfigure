"""Finished drawings stay exactly as reviewed, whatever the row order, process or reload.

Each drawing below is resolved and compared with a recorded hash of its geometry and SVG.
The default of every setting is recorded too, because saved figures leave defaults out.
After a change that is meant to move ink, look at the drawings, then record them again:

    PYTHONPATH=tests uv run python tests/test_frozen_drawings.py
"""

from __future__ import annotations

import hashlib
import json
import math
import runpy
from collections.abc import Callable
from pathlib import Path

import pytest

import finalfigure as ff
from _cartesian import FIGURES
from _registry import FIXTURES, build_doc, render_doc_svg
from finalfigure.geom import Document
from finalfigure.spec import nodes
from finalfigure.spec.properties import UNSET, HasProps

RECORDED = Path(__file__).parent / "oracle" / "drawings.json"
DEFAULTS = RECORDED.with_name("defaults.json")
GALLERY = Path(__file__).parents[1] / "examples" / "gallery"

XY = {"id": ["a", "b", "c", "d"], "x": [1.0, 2.0, 3.0, 4.0], "y": [0.3, 0.7, 0.5, 0.9],
      "g": ["A", "A", "B", "B"], "z": [-1.0, 0.0, 0.5, 2.0]}
FOLLOWED = {"t": [2.0, 3.0, 5.0, 8.0, 9.0, 1.0, 4.0, 4.0, 6.0, 7.0], "died": [1, 0, 1, 1, 0, 1, 1, 0, 1, 1],
            "g": ["a"] * 5 + ["b"] * 5}
DOSED = {"dose": [0.01, 0.1, 1.0, 10.0, 100.0] * 2, "g": ["a"] * 5 + ["b"] * 5,
         "v": [99.0, 91.0, 52.0, 11.0, 2.0, 101.0, 98.0, 88.0, 45.0, 12.0]}
PARTS = {"id": list("pqrs"), "c": ["a", "a", "b", "b"], "g": ["s", "t", "s", "t"], "v": [3.0, 1.0, 2.0, 6.0],
         "lo": [2.5, 0.5, 1.5, 5.0], "hi": [3.5, 1.5, 2.5, 7.0]}
BARS = {"id": ["1", "2", "3"], "c": ["Beta", "Alpha", "Gamma"], "v": [4.0, 2.0, 3.0], "g": ["N", "S", "N"]}
CI = {"id": ["b", "a", "c"], "row": ["Beta", "Alpha", "Gamma"], "at": [3.0, 1.0, 2.0], "lo": [-1.0, 0.5, 2.0],
      "hi": [3.0, 2.5, 8.0], "mid": [1.0, 1.5, 4.0], "g": ["B", "A", "B"], "one": ["s", "s", "s"]}
GRID = [(p, s, float(x)) for p in "BAC" for s in "uv" for x in range(3)]
PANELS = {"id": [f"{p}/{s}/{x}" for p, s, x in GRID], "x": [x for _, _, x in GRID],
          "y": [x + "BAC".index(p) + 0.4 * (s == "v") for p, s, x in GRID],
          "panel": [p for p, _, _ in GRID], "s": [s for _, s, _ in GRID]}
SPREAD = {"id": [str(i) for i in range(12)], "v": [0.2, 0.4, 0.45, 1.1, 1.6, 1.7, 2.2, 2.0, 3.0, 4.0, 5.0, 40.0],
          "w": [1.2, 2.4, 2.0, 3.8, 3.5, 5.1, 5.6, 6.8, 7.0, 7.9, 9.0, 60.0], "g": ["a"] * 6 + ["b"] * 6}
FIELD = {"x": [float(i % 5 - 2) for i in range(25)], "y": [float(i // 5 - 2) for i in range(25)],
         "z": [float((i % 5 - 2) ** 2 + (i // 5 - 2) ** 2) for i in range(25)]}
SPIKE = "M -1 0 L 0 -0.08 L 1 0 L 0 0.08 Z"
HEAT = ff.sequential(domain=[0, 1], range=["#eff6ff", "#1d4ed8"], ticks=[0, 1], tick_labels=["low", "high"])


def _axis(*ticks: float) -> ff.LinearScale:
    return ff.linear(domain=[ticks[0], ticks[-1]], ticks=ticks, tick_labels=[f"{t:g}" for t in ticks])


def _point(name: str | None = None, **mark: object) -> ff.FigureBuilder:
    return ff.Figure(XY, id=name).add(ff.point(**mark), key="id", x="x", y="y")


def _line(width: float = 1.5, name: str | None = None, **channels: str) -> ff.FigureBuilder:
    return ff.Figure(XY, id=name).add(ff.line(width=width), key="id", x="x", y="y", **channels)


def _heat() -> ff.FigureBuilder:
    return ff.Figure(XY).add(ff.point(), key="id", x="x", y="y", color="z").scale(color=HEAT)


def _groups(line: list[str], point: list[str], segment: list[str], levels: list[str]) -> ff.FigureBuilder:
    """Three layers whose groups differ; a blank group is a row that layer leaves out."""
    data = XY | {"line": line, "point": point, "segment": segment, "top": [0.5, 0.9, 0.8, 1.0]}
    return ff.Figure(data).add(ff.line(ink="#dc2626"), key="id", x="x", y="y", color="line").add(
        ff.point(fill="#0f766e"), key="id", x="x", y="y", color="point").add(
        ff.segment(ink="#64748b"), key="id", x="x", y="y", y2="top", color="segment").scale(
        x=_axis(0, 5), y=_axis(0, 1), color=ff.categorical("line", levels=levels, blank="skip")).frame(40, 60, 20, 40)


def _box(**mark: object) -> ff.FigureBuilder:
    data = {"id": ["a", "b"], "left": [10.0, 50.0], "right": [40.0, 90.0], "low": [20.0, 50.0], "high": [40.0, 90.0]}
    return ff.Figure(data).add(ff.rect_xy(**mark), key="id", x="left", x2="right", y="low", y2="high").scale(
        x=_axis(0, 100), y=_axis(0, 100)).frame(40, 20, 10, 40)


def _bar(across: bool = False, values: tuple[float, ...] = (4.0, 2.0, 3.0), name: str | None = None,
         **mark: object) -> ff.FigureBuilder:
    x, y = ("v", "c") if across else ("c", "v")
    return ff.Figure(BARS | {"v": list(values)}, id=name).add(ff.bar(**mark), key="id", x=x, y=y)


def _ci(band: str = "at", across: bool = False, order: str = "sp", width: float = 4.0, r: float = 4.0,
        colors: str = "", **changes: list[float]) -> ff.FigureBuilder:
    """Layers in ``order`` (Segment, Line, Point); those also named in ``colors`` are colored."""
    at, value = ("y", "x") if across else ("x", "y")
    marks = {"s": (ff.segment(width=width, ink="#64748b"), {value: "lo", value + "2": "hi"}),
             "l": (ff.line(width=width), {value: "mid"}), "p": (ff.point(r=r), {value: "mid"})}
    plot = ff.Figure(CI | changes)
    for name in order:
        mark, channels = marks[name]
        color = {"color": "one" if "l" in order else "g"} if name in colors else {}
        plot = plot.add(mark, key="id", **{at: band}, **channels, **color)
    return plot


def _facet(mark: object, cols: int = 2, name: str | None = None, order: list[str] | None = None, **channels: str) -> ff.FigureBuilder:
    return ff.Figure(PANELS, id=name).add(mark, key="id", x="x", y="y", **channels).facet("panel", cols=cols, order=order)


def _labeled() -> ff.FigureBuilder:
    data = {"model": ["model-a", "model-b", "model-c", "model-d"], "org": ["Acme", "Beacon", "Cedar", "Solo"],
            "x": [0.62, 0.78, 0.71, 0.44], "y": [0.51, 0.66, 0.74, 0.40]}
    return ff.Figure(data).add(ff.point(r=3.0), key="model", x="x", y="y", color="org").scale(
        x=ff.linear().nice(5), y=ff.linear().nice(5), color=ff.categorical("org")).annotate(
        ff.direct_labels(text="model", id="names"))


def _rows() -> ff.FigureBuilder:
    return ff.Figure(SPREAD)


def _transforms_page() -> ff.PageBuilder:
    """Panels of one row line up whatever statistic each one draws."""
    rows = {name: ff.Figure(SPREAD, id=name) for name in ("hist", "density", "box", "fit")}
    plots = (rows["hist"].hist("v"), rows["density"].add(ff.line(), ff.density("v"), x="x", y="density"),
             rows["box"].boxplot("v", "g", ["a", "b"]),
             rows["fit"].add(ff.point(), key="id", x="v", y="w").regression("v", "w"))
    return ff.page(size=(1100, 300), margins=30, unit="pt").row(
        plots, widths=[245] * 4, height=200, gap=20, unit="pt")


def _page() -> ff.PageBuilder:
    plots = (_point("a"), _line(name="b", color="g"), _facet(ff.point(), name="c"), _bar(name="d"))
    page = ff.page(size=(600, 520), margins=30, unit="pt", labels="A")
    return page.row(plots[:2], widths=[250, 250], height=200, gap=20, unit="pt").row(
        plots[2:], widths=[300, 200], height=200, gap=20, unit="pt")


DRAWINGS: dict[str, Callable[[], ff.FigureBuilder | ff.PageBuilder]] = {
    "point": _point,
    "point-color": lambda: ff.Figure(XY).add(ff.point(), key="id", x="x", y="y", color="g"),
    "point-large": lambda: _point(r=40.0),
    "point-shape": lambda: _point(r=15.0, shape=SPIKE, stroke_color="#111111", stroke_width=15.0),
    "point-shape-legend": lambda: ff.Figure(XY).add(
        ff.point(r=5.0, shape=SPIKE, stroke_color="#111111", stroke_width=8.0), key="id", x="x", y="y", color="g"),
    "point-shape-syntax": lambda: _point(shape="M-1,-1L1e0,-1L0 0L1E0 1L-1,0.5Z", r=9.0, hollow=True, stroke_width=1.0),
    "point-shape-crossing": lambda: _point(shape="M -1 -1 L 1 1 L -1 0.5 L 0.5 -1 Z", r=9.0, opacity=0.25),
    "point-tiny": lambda: ff.Figure(XY | {"x": [1e-295, 3e-285, 1e-265, 1e-255], "y": [1e-5, 3e-5, 9.5e-5, 5e-5]}).add(
        ff.point(), key="id", x="x", y="y").scale(x=ff.log(
            domain=[1e-300, 1e-250], ticks=[1e-300, 1e-275], tick_labels=["1e-300", "1e-275"], minor_ticks=[1e-290])),
    "legend-grid": lambda: ff.Figure({
        "id": ["1", "2", "3"], "row": ["Alpha\nfirst arm", "Beta", "Gamma"], "at": [2.0, 1.0, 3.0],
        "g": ["A longer name", "B", "Another"]}).add(ff.point(), key="id", x="at", y="row", color="g").add(
            ff.text(content="note", dx=4, dy=-9, align="left"), x=ff.val(1), y=ff.val("Beta")).frame(90, 80, 60, 40).scale(
                x=_axis(0, 2, 4), y=ff.band(["Alpha\nfirst arm", "Beta", "Gamma"])).guide(
                    legend="g", orient="top-grid").guide(axis="y", multiline_align="first"),
    "facet-row-labels": lambda: ff.Figure({
        "id": ["1", "2", "3", "4"], "row": [1.0, 2.0] * 2, "at": [1.0, 2.0, 3.0, 2.5], "p": ["A", "A", "B", "B"]}).add(
            ff.point(), key="id", x="at", y="row").add(
            ff.text(format=".1f", dx=-8, dy=-9), key="id", y="row", text="at").facet("p"),
    "facet-header-fill": lambda: ff.Figure({
        "id": ["1", "2", "3", "4"], "x": [1.0, 2.0, 3.0, 2.0], "y": [1.0, 2.0, 2.0, 3.0], "p": ["A", "A", "B", "B"]}).add(
            ff.point(), key="id", x="x", y="y").facet("p", strip_fill="#e2e8f0", panel_fill="#f8fafc"),
    "point-one-value": lambda: ff.Figure({"id": ["a", "b"], "x": [1.0, 2.0], "y": [3.0, 3.0]}).add(
        ff.point(), key="id", x="x", y="y"),
    "point-reversed": lambda: _point().scale(x=_axis(4, 2, 0)),
    "point-one-x": lambda: _point().scale(x=_axis(0, 5)).frame(40, 20, 10, 40),
    "point-offset": lambda: ff.Figure(XY | {"y": [1e9, 1e9 + 10, 1e9 + 4, 1e9 + 2]}).add(
        ff.point(), key="id", x="x", y="y"),
    "point-heat": lambda: _heat(),
    "point-heat-guides": lambda: _heat().guide(legend="color", title="Heat").guide(
        axis="x", title="Across", ticks=False).guide(grid="x", title="#cbd5e1", grid_dash=[2.0, 3.0]),
    "point-heat-untitled": lambda: _heat().guide(legend="color", title=""),
    "point-heat-bare": lambda: _heat().guide(legend="none"),
    "line": _line,
    "line-color": lambda: _line(color="g"),
    "line-ties": lambda: ff.Figure(XY | {"x": [1.0, 2.0, 2.0, 4.0], "step": [1, 3, 2, 4]}).add(
        ff.line(), key="id", x="x", y="y", order="step").scale(
        x=_axis(0, 5), y=_axis(0, 1)).frame(40, 20, 10, 40),
    "line-faded": lambda: ff.Figure(XY).add(ff.line(opacity=0.5, dash=(4, 3)), key="id", x="x", y="y"),
    "line-wide": lambda: _line(50.0),
    "line-exact": lambda: _line(6.0).scale(x=_axis(1, 4), y=_axis(0.3, 0.9)),
    "line-point": lambda: _line(color="g").add(ff.point(r=8.0), key="id", x="x", y="y", color="g"),
    "point-line": lambda: ff.Figure(XY).add(ff.point(), key="id", x="x", y="y").add(
        ff.line(width=30.0), key="id", x="x", y="y"),
    "groups-skipped": lambda: _groups(["A", "A", "B", "B"], ["A", "", "B", ""], ["", "A", "", "B"], ["A", "B"]),
    "groups-own": lambda: _groups(["A", "A", "B", "B"], ["p", "", "q", "p"], ["", "s", "t", "s"], ["A", "B"]),
    "groups-unused": lambda: ff.Figure(XY).add(ff.line(), key="id", x="x", y="y", color="g").add(
        ff.point(), key="id", x="x", y="y", color="g").scale(color=ff.categorical("g", levels=list("CADBE"))),
    "rect": lambda: _box(fill="#7095c2", fill_opacity=0.3, stroke_width=1.0, stroke_opacity=0.8),
    "rect-rounded": lambda: _box(corner_radius=50.0),
    "arc": lambda: ff.Figure(XY | {"from": [0.0, 1.0, 2.0, 3.0], "to": [math.pi / 90 * 1.0005, 1.0, 2.0 + math.pi, 9.0]}).add(
        ff.arc(radius=20), key="id", x="x", y="y", theta="from", theta2="to").scale(
        x=_axis(0, 5), y=_axis(0, 1)).frame(40, 20, 10, 40),
    "area": lambda: ff.Figure(XY).add(ff.area(), key="id", x="x", y="y"),
    "area-below": lambda: ff.Figure(XY).add(ff.area(baseline=10.0, fill="#0f766e"), key="id", x="x", y="y"),
    "bar": _bar,
    "bar-groups": lambda: ff.Figure(PARTS).add(ff.bar(), x="c", y="v", color="g").add(
        ff.segment(cap=4), x="c", y="lo", y2="hi", dodge="g", key="id"),
    "bar-groups-across": lambda: ff.Figure(PARTS).add(ff.bar(), x="v", y="c", color="g"),
    "bar-stack": lambda: ff.Figure(PARTS).add(ff.bar(stack=True), x="c", y="v", color="g"),
    "bar-stack-percent": lambda: ff.Figure(PARTS).add(ff.bar(stack="percent"), x="v", y="c", color="g"),
    "point-spread": lambda: ff.Figure({"id": list("abcdefghijklm"), "c": ["a"] * 9 + ["b"] * 4,
                                       "v": [1, 1, 1.02, 1.1, 1.1, 1.5, 2, 2, 2, 1, 3, 3, 3]}).add(
        ff.point(spread=True), key="id", x="c", y="v"),
    "survival": lambda: ff.Figure(FOLLOWED).survival("t", "died", "g", band=True, at_risk=True),
    "dose-response": lambda: ff.Figure(DOSED).add(
        ff.line(), ff.dose_response("dose", "v", "g", bottom=0), x="dose", y="response", color="g").scale(x=ff.log()),
    "bar-negative": lambda: _bar(values=(-4.0, -2.0, -3.0)),
    "bar-baseline": lambda: _bar(values=(6.0, 8.0, 12.0), baseline=10.0),
    "bar-color": lambda: ff.Figure(BARS).add(ff.bar(), key="id", x="c", y="v", color="g"),
    "bar-levels": lambda: _bar(size=18.0).scale(x=ff.band(["Before", "Gamma", "Beta", "Alpha"])),
    "bar-slanted": lambda: _bar().guide(axis="x", label_angle=-75.0),
    "bar-faded": lambda: _bar(fill="#111111", fill_opacity=0.6, stroke_opacity=0.7),
    "bar-legend-rows": lambda: ff.Figure(BARS).add(ff.bar(size=20), key="id", x="c", y="v", color="g").scale(
        x=ff.band(["Alpha", "Beta", "Gamma"]), y=_axis(0, 2, 4)).frame(40, 20, 41, 60).guide(
        axis="x", label_angle=-45).guide(legend="g", title="", orient="top-grid", values=["N"]),
    "bar-bracket": lambda: _bar(size=20).scale(x=ff.band(["Alpha", "Beta", "Gamma"]), y=_axis(0, 5)).frame(
        40, 20, 10, 40).add(ff.sig_bracket(hook=0.2, ink="#0f172a", text="ns", text_dy=-6), x=ff.val("Alpha"),
                            x2=ff.val("Beta"), y=ff.val(4.5)),
    "bar-numbers": lambda: ff.Figure(BARS | {"c": [2**62 + 1, 2**62, 9]}).add(ff.bar(), key="id", x="c", y="v"),
    "bar-exact": lambda: _bar().scale(y=_axis(0, 2, 4)),
    "bar-across": lambda: _bar(across=True),
    "bar-across-two-lines": lambda: ff.Figure(BARS | {"c": ["Control group\n(no treatment)", "Alpha", "Gamma"]}).add(
        ff.bar(size=18), key="id", x="v", y="c").scale(
        x=_axis(0, 2, 5), y=ff.band(["Control group\n(no treatment)", "Alpha", "Gamma"])).frame(90, 20, 10, 40),
    "bar-across-bracket": lambda: _bar(across=True, size=18).scale(
        x=_axis(0, 5), y=ff.band(["Alpha", "Beta", "Gamma"])).frame(50, 20, 10, 40).add(
        ff.sig_bracket(hook=0.2, ink="#0f172a", text="ns", text_dx=4), x=ff.val(4.5), y=ff.val("Alpha"), y2=ff.val("Beta")),
    "bar-across-baseline": lambda: _bar(across=True, values=(6.0, 8.0, 12.0), baseline=10.0),
    "bar-across-levels": lambda: _bar(across=True, size=18.0).scale(y=ff.band(["Gamma", "spare", "Beta", "Alpha"])),
    "bar-across-rule": lambda: _bar(across=True).add(ff.rule(), key="r", x=ff.val(2.5)),
    "ci": lambda: _ci(colors="sp"),
    "ci-neutral": lambda: _ci(order="ps", colors="p"),
    "ci-wide": lambda: _ci(width=60.0, r=30.0),
    "ci-across": lambda: _ci(across=True, width=30.0, r=15.0),
    "ci-reversed": lambda: _ci(lo=[2.0, 3.0, 1.0], hi=[0.0, 3.0, 4.0]),
    "ci-line": lambda: _ci(order="slp", colors="lp"),
    "ci-line-join": lambda: _ci(order="pls", width=8.0, r=1.0, colors="lp",
                                lo=[0.0, 0.0, 100.0], hi=[0.0, 0.0, 100.0], mid=[0.0, 0.0, 100.0]),
    "forest": lambda: _ci("row", across=True, colors="sp"),
    "forest-exact": lambda: _ci("row", across=True).scale(x=_axis(8, 4, -1)),
    "ci-dashed": lambda: ff.Figure(CI).add(
        ff.segment(opacity=0.5, dash=(4, 3)), key="id", x="at", y="lo", y2="hi"),
    "forest-rule": lambda: _ci("row", across=True).add(ff.rule(width=6.0, color="#dc2626"), key="r", x=ff.val(-12.0)),
    "forest-upright": lambda: _ci("row", r=12.0).scale(y=_axis(-1, 4, 8)),
    "rule-first": lambda: ff.Figure(XY).add(
        ff.rule(width=3.0, dash=(5.0, 2.0), color="#dc2626", opacity=0.4), key="r", y=ff.val(2.2)).add(
        ff.line(), key="id", x="x", y="y", color="g"),
    "rule-wide": lambda: _point().add(ff.rule(width=126.98), key="r", x=ff.val(7.3)),
    "rule-area": lambda: ff.Figure(XY).add(ff.area(), key="id", x="x", y="y").add(ff.rule(), key="r", y=ff.val(1.5)),
    "facet-point": lambda: _facet(ff.point(), color="s"),
    "facet-line": lambda: _facet(ff.line(width=2.0, dash=(4.0, 2.0)), color="s"),
    "facet-exact": lambda: _facet(ff.point(), cols=3, order=list("CAB")).scale(x=_axis(0, 1, 2)),
    "labels": _labeled,
    "labels-small": lambda: _labeled().theme("default").size(200, 216, "pt"),
    "histogram": lambda: _rows().hist("v", width=0.5, start=0.0),
    "histogram-default": lambda: _rows().hist("w"),
    "density": lambda: _rows().add(ff.line(), ff.density("v"), x="x", y="density"),
    "means": lambda: _rows().add(ff.bar(), ff.aggregate("g", ["v"], ["mean"]), x="g", y="mean_v"),
    "means-across": lambda: _rows().add(ff.bar(size=40), ff.aggregate("g", ["v"], ["mean"]), x="mean_v", y="g"),
    # Files saved before path_id existed name a smoothed line with its key.
    "smooth-old-key": lambda: _rows().add(
        ff.line(), ff.smooth("rolling", "v", "w", window=3, key="id"), key="rolling", x="x", y="smooth"),
    "smooth": lambda: _rows().add(
        ff.line(), ff.smooth("rolling", "v", "w", window=3, key="id"), path_id="rolling", x="x", y="smooth"),
    "boxplot": lambda: _rows().boxplot("v", "g", ["a", "b"]),
    "violin": lambda: _rows().violin("v", "g", ["b", "a"]).scale(y=_axis(-20, 0, 60)).frame(40, 20, 10, 40),
    "regression": lambda: _rows().add(ff.point(), key="id", x="v", y="w").regression("v", "w"),
    "contour": lambda: ff.Figure(FIELD).add(
        ff.line(), ff.contour(x="x", y="y", z="z", levels=[1.5, 2.5]), x="x", y="y", color="level",
        detail="path", order="order", key="contour_key").scale(x=_axis(-2, 0, 2), y=_axis(-2, 0, 2)).frame(
        40, 60, 20, 40),
    "page": _page,
    "page-transforms": _transforms_page,
    "compose": lambda: ff.compose([[_point("a").size(400, 300, "pt"), _bar(name="b")],
                                   [_line(name="c").size(300, 200, "pt")]], labels="a"),
} | {
    f"{name}-frame": lambda name=name: FIGURES[name]().spec().clone(layout=UNSET, panel_insets=UNSET)
    for name in ("line-series", "point-series", "symbol-gallery", "log-scatter", "line-threshold", "color-scatter")
}


WIRE = {
    ff.FigureSpec: (nodes.to_json, nodes.from_json),
    nodes.Compose: (nodes.compose_to_json, nodes.compose_from_json),
    nodes.Page: (nodes.page_to_json, nodes.page_from_json),
}


def _hash(drawing: Document) -> str:
    text = json.dumps(drawing.to_json(), sort_keys=True) + render_doc_svg(drawing)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _spec(name: str) -> ff.FigureSpec | nodes.Compose | nodes.Page:
    plot = DRAWINGS[name]() if name in DRAWINGS else FIXTURES[name].author()
    return plot if isinstance(plot, ff.FigureSpec) else plot.spec()


def _gallery(path: Path) -> Document:
    """The drawing a gallery script saves, without writing its file."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ff.FigureBuilder, "savefig", lambda self, *args, **kwargs: None)
        return runpy.run_path(str(path))["plot"].resolve()


def _drawing(name: str) -> str:
    if name in DRAWINGS:
        return _hash(ff.resolve(_spec(name)))
    return _hash(_gallery(SCRIPTS[name]) if name in SCRIPTS else build_doc(name))


SCRIPTS = {f"gallery/{path.stem}": path for path in sorted((GALLERY / "everyday").glob("*.py"))}
NAMES = [*DRAWINGS, *SCRIPTS, *FIXTURES]


@pytest.mark.parametrize("name", NAMES)
def test_drawing_is_unchanged(name: str) -> None:
    assert _drawing(name) == json.loads(RECORDED.read_text())[name], (
        f"{name} is drawn differently; if that is intended, look at it and record it again"
    )


@pytest.mark.parametrize("name", [*DRAWINGS, *FIGURES])
def test_drawing_is_clean_and_survives_reloading_and_row_order(name: str) -> None:
    spec = _spec(name)
    write, read = WIRE[type(spec)]
    authored = write(spec)
    document = ff.resolve(spec)
    if name in DRAWINGS:
        ff.check(document, overlaps=True, trimmed=True)
    assert write(spec) == authored, "drawing changed the figure"
    original = _hash(document)
    loaded = read(authored)
    assert write(loaded) == authored, "loading lost a setting"
    assert _hash(ff.resolve(loaded)) == original, "reloading changed the drawing"
    if isinstance(spec, ff.FigureSpec):
        columns = {field: values[::-1] for field, values in spec.data.columns.items()}
        turned = spec.clone(data=ff.InlineData(columns=columns, dtypes=spec.data.dtypes))
        assert _hash(ff.resolve(turned)) == original, "reversing the rows changed the drawing"


def test_a_saved_page_keeps_its_checks() -> None:
    page = _page().checks(overlaps=True).spec()
    assert nodes.page_from_json(nodes.page_to_json(page)).checks == page.checks


def _defaults() -> dict[str, dict[str, str]]:
    """What a saved figure means where it leaves a setting out."""
    found, kinds = {}, [HasProps]
    while kinds:
        kind = kinds.pop()
        kinds += kind.__subclasses__()
        settings = {name: repr(prop.default) for name, prop in kind.__properties__.items() if prop.default is not UNSET}
        if settings and kind.__module__.startswith("finalfigure."):
            found[kind.__name__] = dict(sorted(settings.items()))
    return dict(sorted(found.items()))


def test_settings_left_out_of_saved_figures_keep_their_meaning() -> None:
    assert _defaults() == json.loads(DEFAULTS.read_text())


if __name__ == "__main__":
    DEFAULTS.write_text(json.dumps(_defaults(), indent=1) + "\n")
    RECORDED.write_text(json.dumps({name: _drawing(name) for name in NAMES}, indent=1) + "\n")
