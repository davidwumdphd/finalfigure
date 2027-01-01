"""Every mark is drawn where its axis says, or the plot is refused.

A figure that looks fine and is wrong is the worst thing this package can make, and the
mistakes come from combinations: a kind of data, with a kind of layer, on a kind of axis.
So these tests cross them, and read each mark's place back against the tick labels.
"""

from __future__ import annotations

import datetime
import io
import itertools
import math
import pathlib
import random
import struct
from collections.abc import Callable, Iterator
from itertools import pairwise

import pandas as pd
import pytest
from _marks_cases import _items, _walk
from PIL import Image

import finalfigure as ff
from finalfigure.geom import RGB, Document, GlyphRun, Markers, Path, _placed_items
from finalfigure.resolve import ResolveError
from finalfigure.scales.ticks import nice, tick_texts, ticks

_NEAR = 0.05


def _ticks(doc: Document, axis: str) -> dict[str, float]:
    """The place of each tick label along ``axis``."""
    out: dict[str, float] = {}
    at: float | None = None
    for group, item in _walk(doc.root):
        if group.role != "axis" or group.id.split("/")[0] != f"axis-{axis}":
            continue
        if isinstance(item, Path):
            x0, y0, x1, y1 = item.points
            short = max(abs(x1 - x0), abs(y1 - y0)) < 8
            at = (x0 if axis == "x" else y0) if short else None
        elif isinstance(item, GlyphRun) and at is not None:
            out[item.text], at = at, None
    return out


def _points(doc: Document) -> dict[str, tuple[float, float]]:
    return {key: place for _, item in _walk(doc.root) if isinstance(item, Markers)
            for key, place in zip(item.keys, item.positions, strict=True)}


def _corners(doc: Document, *ids: str) -> list[tuple[float, float]]:
    """The corners of the drawn lines, or of those in the groups named by ``ids``."""
    return [corner for group, item in _walk(doc.root)
            if isinstance(item, Path) and group.role == "mark" and (not ids or group.id.startswith(ids))
            for corner in zip(item.points[::2], item.points[1::2], strict=True)]


def _drawn(plot: ff.FigureBuilder) -> Document | None:
    """The drawing, or None if the plot is refused."""
    try:
        return plot.resolve()
    except (ResolveError, ValueError, TypeError):
        return None


def _near(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return math.dist(a, b) < _NEAR


# --- numbers and dates ---------------------------------------------------------------

_DAYS = [datetime.date(2024, 1, 1), datetime.date(2024, 1, 2), datetime.date(2024, 3, 1), datetime.date(2024, 10, 1)]
_KINDS: dict[str, tuple[list[object], list[float]]] = {
    "numbers": ([1, 2, 5, 40], [1, 2, 5, 40]),
    "numbers as text": (["1", "2", "5", "40"], [1, 2, 5, 40]),
    "dates": (list(_DAYS), [day.toordinal() for day in _DAYS]),
    "dates as text": ([str(day) for day in _DAYS], [day.toordinal() for day in _DAYS]),
    "timestamps": ([pd.Timestamp(day) for day in _DAYS], [day.toordinal() for day in _DAYS]),
}
# What one cell of a real spreadsheet column can hold instead of its value.
_SLIPS: dict[str, Callable[[object], object]] = {
    "clean": lambda value: value,
    "a space": lambda value: f"{value} ",
    "N/A": lambda value: "N/A",
    "blank": lambda value: "",
    "None": lambda value: None,
    "nan": lambda value: float("nan"),
    "another date style": lambda value: "01/02/2024",
    "text": str,
}
_LAYERS: dict[str, Callable[[ff.FigureBuilder, str, str], ff.FigureBuilder]] = {
    "points": lambda plot, a, b: plot,
    "a line": lambda plot, a, b: plot.add(ff.line(), **{a: "at", b: "v"}),
    "a step line": lambda plot, a, b: plot.add(ff.line(step=True), **{a: "at", b: "v"}),
    "an ordered line": lambda plot, a, b: plot.add(ff.line(), order="row", **{a: "at", b: "v"}),
    "error bars": lambda plot, a, b: plot.add(ff.segment(cap=4), **{a: "at", b: "low", f"{b}2": "high"}),
    "a band": lambda plot, a, b: plot.add(ff.area(), **{a: "at", b: "low", f"{b}2": "high"}),
    "error bars and a line": lambda plot, a, b: _LAYERS["a line"](_LAYERS["error bars"](plot, a, b), a, b),
    "a rule": lambda plot, a, b: plot.add(ff.rule(), **{b: ff.val(2)}),
    "colors": lambda plot, a, b: plot,
}


def _spaced(doc: Document, axis: int, truth: list[float]) -> bool:
    """Whether the four points are as far apart as their values are."""
    at = [_points(doc)[key][axis] for key in "abcd"]
    scale = (at[3] - at[0]) / (truth[3] - truth[0])
    return all(abs(at[0] + scale * (value - truth[0]) - place) < _NEAR for place, value in zip(at, truth, strict=True))


@pytest.mark.parametrize("axis", ["x", "y"])
@pytest.mark.parametrize("layer", _LAYERS)
@pytest.mark.parametrize("kind", _KINDS)
def test_numbers_and_dates_keep_their_distances(kind: str, layer: str, axis: str) -> None:
    values, truth = _KINDS[kind]
    other = "y" if axis == "x" else "x"
    for slip, change in _SLIPS.items():
        column = [values[0], change(values[1]), *values[2:]]
        data = {"id": list("abcd"), "row": [0, 1, 2, 3], "at": column, "v": [1, 2, 3, 4], "low": [0, 1, 2, 3],
                "high": [2, 3, 4, 5], "c": list("uuww")}
        plot = ff.Figure(data).add(ff.point(), key="id", **{axis: "at", other: "v"}, **({"color": "c"} if layer == "colors" else {}))
        doc = _drawn(_LAYERS[layer](plot, axis, other))
        if doc is None:
            assert slip != "clean" or (axis == "y" and "band" in layer), "a clean column was refused"
        elif not (kind == "numbers as text" and layer == "error bars" and slip in ("N/A", "another date style")):
            # That one is groups on purpose, such as "5", "12" and "All". Each is named on the axis.
            assert _spaced(doc, "xy".index(axis), truth), slip


# --- one row, several layers -----------------------------------------------------------

_SCALES: dict[str, Callable[[], object]] = {
    "as drawn": lambda: None,
    "reversed": lambda: ff.linear(domain=[45, 0.5]),
    "log": lambda: ff.log(),
    "log, reversed": lambda: ff.log(domain=[100, 0.5]),
}
_ROWS = {"id": list("abcd"), "p": [1, 2, 5, 40], "q": [30, 3, 9, 2], "low": [20, 2, 8, 1], "high": [40, 4, 10, 3],
         "row": [2, 0, 3, 1]}


@pytest.mark.parametrize("turned", [False, True])
@pytest.mark.parametrize("y_scale", _SCALES)
@pytest.mark.parametrize("x_scale", _SCALES)
def test_layers_that_share_a_row_meet_at_its_place(x_scale: str, y_scale: str, turned: bool) -> None:
    x, y = ("y", "x") if turned else ("x", "y")
    scales = {name: scale for name, scale in (("x", _SCALES[x_scale]()), ("y", _SCALES[y_scale]())) if scale}
    base = ff.Figure(_ROWS).add(ff.point(), key="id", **{x: "p", y: "q"})
    base = base.scale(**scales) if scales else base

    def ends(**fields: str) -> set[tuple[float, float]]:
        """Where a point would be at each of these columns, on the axes ``base`` and a mark share."""
        return set(_points(together(ff.point(), key="id2", **fields)).values())

    def together(mark: object, **channels: object) -> Document:
        data = {**_ROWS, "id2": [f"{key}2" for key in _ROWS["id"]]}
        plot = ff.Figure(data).add(ff.point(), key="id", **{x: "p", y: "q"})
        for column in ("low", "high"):
            plot = plot.add(ff.point(), key="id2" if column == "low" else "id", **{x: "p", y: column})
        plot = plot.add(mark, **channels)
        return (plot.scale(**scales) if scales else plot).resolve()

    def at(doc: Document) -> dict[str, dict[str, tuple[float, float]]]:
        """The place of each row in each of the three point layers, in the order they were added."""
        layers = [item for _, item in _walk(doc.root) if isinstance(item, Markers)]
        return {name: dict(zip("abcd", (place for _, place in sorted(zip(item.keys, item.positions, strict=True))), strict=True))
                for name, item in zip(("q", "low", "high"), layers, strict=False)}

    for order in ({}, {"order": "row"}):
        doc = together(ff.line(), **{x: "p", y: "q"}, **order)
        corners, places = _corners(doc), at(doc)["q"]
        rows = "bdac" if order else "dbca" if turned else "abcd"
        found = [corners.index(next(c for c in corners if _near(c, places[row]))) for row in rows]
        assert found in (sorted(found), sorted(found, reverse=True))

    doc = together(ff.segment(), **{x: "p", y: "low", f"{y}2": "high"})
    corners, places = _corners(doc), at(doc)
    assert all(any(_near(corner, places[name][row]) for corner in corners) for name in ("low", "high") for row in "abcd")

    if not turned:
        doc = together(ff.area(), x="p", y="low", y2="high")
        corners, places = _corners(doc), at(doc)
        assert all(any(_near(corner, places[name][row]) for corner in corners) for name in ("low", "high") for row in "abcd")

    for channel, value, place in ((x, 5, "c"), (y, 9, "c")):
        doc = together(ff.rule(), **{channel: ff.val(value)})
        side = "xy".index(channel)
        assert all(abs(corner[side] - at(doc)["q"][place][side]) < _NEAR for corner in _corners(doc))

    for order in ({}, {"order": "p"}):
        doc = together(ff.line(step=True), **{x: "p", y: "q"}, **order)
        corners, places, side = _corners(doc), at(doc)["q"], "xy".index("x")
        if not turned:  # each value holds until the next row
            for row, after in zip("abc", "bcd", strict=True):
                assert any(_near(corner, (places[after][side], places[row][1])) for corner in corners)


# --- groups ----------------------------------------------------------------------------

_GROUPS: dict[str, list[object]] = {
    "names": ["Drug", "Vehicle", "Combo"],
    "numbers": [1, 2, 3],
    "numbers from zero": [0, 1, 2],
    "numbers in no order": [3, 1, 2],
    "decimals": [0.5, 1.0, 2.5],
    "numbers as text": ["10", "2", "1"],
    "codes": ["01", "1", "02"],
    "mixed": ["5", "12", "All"],
    "dates": ["2024-01-08", "2024-01-01", "2024-03-01"],
    "yes or no": [True, False],
}


def _group_plots(groups: list[object]) -> Iterator[tuple[str, str, ff.FigureBuilder]]:
    """Plots of ``groups``, each with a name and the axis the groups are on."""
    rows = [(group, value) for i, group in enumerate(groups) for value in (3.0 + i, 5.0 + 2 * i, 4.0 + i)]
    data = {"id": [f"r{i}" for i in range(len(rows))], "g": [group for group, _ in rows], "v": [value for _, value in rows]}
    ordered = {**data, "g": pd.Categorical(data["g"], categories=groups, ordered=True)}
    band = ff.band(list(map(str, groups)))
    for name, columns in (("in a list", data), ("in pandas", pd.DataFrame(ordered))):
        plot = ff.Figure(columns)
        yield f"box plot, {name}", "x", plot.boxplot("v", "g", groups)
        yield f"box plot and points, {name}", "x", plot.boxplot("v", "g", groups).add(ff.point(), key="id", x="g", y="v")
        yield f"violin, {name}", "x", plot.violin("v", "g", groups)
        yield f"sina, {name}", "x", plot.sina("v", "g", groups)
        yield f"bars, {name}", "x", plot.add(ff.bar(), ff.summary("v", "g"), x="g", y="center")
        for axis, other in ("xy", "yx"):
            whisker = {axis: "g", other: "low", f"{other}2": "high"}
            means = plot.add(ff.segment(), ff.summary("v", "g", error="range"), **whisker).add(
                ff.point(), ff.summary("v", "g"), **{axis: "g", other: "center"})
            yield f"points on a band, {name}", axis, plot.add(ff.point(), key="id", **{axis: "g", other: "v"}).scale(**{axis: band})
            yield f"bars on a band, {name}", axis, plot.add(
                ff.bar(), ff.summary("v", "g"), **{axis: "g", other: "center"}).scale(**{axis: band})
            yield f"means, {name}", axis, means
            yield f"means on a band, {name}", axis, means.scale(**{axis: band})


@pytest.mark.parametrize("kind", _GROUPS)
def test_a_group_is_drawn_and_marked_at_its_own_label(kind: str) -> None:
    groups = _GROUPS[kind]
    for name, axis, plot in _group_plots(groups):
        ticks = _ticks(plot.resolve(), axis)
        if name.startswith("means,") and set(ticks) != set(map(str, groups)):
            continue  # numbers and dates on their own axis, which the tests above check
        assert set(ticks) == set(map(str, groups)) and len(set(ticks.values())) == len(groups), name
        side, other = "xy".index(axis), "y" if axis == "x" else "x"
        for key, place in _points(plot.resolve()).items():
            if key.startswith("r") and "sina" not in name and "violin" not in name:
                assert abs(place[side] - ticks[str(groups[int(key[1:]) // 3])]) < (12 if "box plot," in name else _NEAR), name
        for group, last in zip(groups, [*groups[1:], groups[0]], strict=True):
            for value, end in ((group, last), (str(group), str(last))):
                if isinstance(value, bool):
                    continue
                label = f"{name}: {value!r}"
                rule = _drawn(plot.add(ff.rule(), key="k", **{axis: ff.val(value)}))
                text = _drawn(plot.add(ff.text(content="here", align="left", fill="#dc2626"), **{axis: ff.val(value), other: ff.val(4.5)}))
                bracket = _drawn(plot.add(ff.sig_bracket(hook=0.1), key="k",
                                          **{axis: ff.val(value), f"{axis}2": ff.val(end), other: ff.val(9.5)}))
                assert isinstance(value, (int, float)) or rule and text and bracket, f"{label} was refused"
                if rule:
                    at = _ticks(rule, axis)[str(group)]
                    assert all(abs(corner[side] - at) < _NEAR for corner in _corners(rule, "k")), label
                if text:
                    assert abs(_text_place(text, "here")[side] - _ticks(text, axis)[str(group)]) < 4, label
                if bracket:
                    at = sorted(_ticks(bracket, axis)[str(member)] for member in (group, last))
                    drawn = [corner[side] for corner in _corners(bracket, "segment/k")]
                    assert (min(drawn), max(drawn)) == pytest.approx(at, abs=_NEAR), label


def _text_place(doc: Document, text: str) -> tuple[float, float]:
    return next((pos.x, pos.y) for group, _ in _walk(doc.root) for pos, item in group.items
                if isinstance(item, GlyphRun) and item.text == text)


@pytest.mark.parametrize("vertical", [True, False])
def test_bracket_points_survive_reload_and_resize(tmp_path: pathlib.Path, vertical: bool) -> None:
    across, along = ("x", "y") if vertical else ("y", "x")
    plot = (ff.Figure({"group": ["A", "B"], "n": [0.4, 0.6]}, id="pair")
            .add(ff.point(), **{along: "group", across: "n"})
            .scale(**{across: ff.linear(ticks=[0.5, 1], tick_labels=["half", "one"])})
            .add(ff.sig_bracket(hook=5, hook_unit="pt", offset_pt=42), key="pair",
                 **{along: ff.val("A"), along + "2": ff.val("B"), across: ff.val(1)}))
    plot.save_spec(tmp_path)
    saved = ff.Figure.load(tmp_path / "pair" / "spec.json")
    index = 0 if vertical else 1
    for width in (382, 504):
        doc = saved.size(width, width / 2, unit="pt").resolve()
        start, end, *hooks = _corners(doc, "segment/pair")
        target = _ticks(doc, across)["one"] + (42 if vertical else -42)
        assert (start[index], end[index]) == pytest.approx((target, target))
        ends = sorted(pt[1 - index] for pt in (start, end))
        assert ends == pytest.approx(sorted(_ticks(doc, along).values()))
        assert [math.dist(a, b) for a, b in itertools.batched(hooks, 2)] == pytest.approx([5, 5])


@pytest.mark.parametrize("vertical", [False, True])
def test_bracket_reports_how_to_move_its_own_label(vertical: bool) -> None:
    axis = ff.linear(domain=[0, 100])
    plot = (ff.Figure({"x": [25, 75], "y": [25, 75]}).add(ff.point(), x="x", y="y")
            .scale(x=axis, y=axis))
    along, across = ("y", "x") if vertical else ("x", "y")
    span = {along: ff.val(25), along + "2": ff.val(75), across: ff.val(90)}
    setting, shift = ("text_dx", 3) if vertical else ("text_dy", -3)
    bracket = ff.sig_bracket(hook=5, hook_unit="pt", width=2, text="P = 0.003")
    with pytest.raises(ResolveError, match=f"bracket 'pair' crosses its own label .*{setting}"):
        plot.add(bracket, key="pair", **span).resolve()
    plot.add(bracket.clone(**{setting: shift}), key="pair", **span).resolve()


def test_bracket_must_clear_the_printed_values() -> None:
    data = {"row": ["A", "B", "C"], "n": [0.6, 0.1, 0.4], "note": ["High", "Low", "Middle of the range"]}
    plot = (ff.Figure(data, y="row").add(ff.point(), key="row", x="n")
            .add(ff.text(align="left", format=".0%"), text="n")
            .add(ff.text(align="left"), text="note").scale(y=ff.band(data["row"])))
    span = dict(x=ff.val(1), y=ff.val("A"), y2=ff.val("C"))
    with pytest.raises(ResolveError, match="bracket 'pair' crosses the text 'Middle of the range'"):
        plot.add(ff.sig_bracket(hook=5, hook_unit="pt", offset_pt=90), key="pair", **span).resolve()
    plot.add(ff.sig_bracket(hook=5, hook_unit="pt", offset_pt=112), key="pair", **span).resolve()


@pytest.mark.parametrize("along, offset", [("y", -30), ("x", -8)])
def test_negative_bracket_offsets_must_clear_axis_labels(along: str, offset: int) -> None:
    across = "x" if along == "y" else "y"
    rows = ["Alpha group", "Beta group", "Gamma group"] if along == "y" else ["A", "B", "C"]
    plot = (ff.Figure({"row": rows, "n": [0.3, 0.7, 0.6]})
            .add(ff.point(), **{along: "row", across: "n"})
            .scale(**{along: ff.band(rows), across: ff.linear(domain=[0, 1])}))
    span = {along: ff.val(rows[0]), along + "2": ff.val(rows[-1]), across: ff.val(0)}
    with pytest.raises(ResolveError, match=f"bracket crosses the text {rows[0]!r}"):
        plot.add(ff.sig_bracket(hook=-5, hook_unit="pt", offset_pt=offset), **span).resolve()
    plot.add(ff.sig_bracket(hook=-5, hook_unit="pt", offset_pt=-2), **span).resolve()


def test_framed_annotation_can_sit_between_bracket_hooks_but_not_on_one() -> None:
    axis = ff.linear(domain=[0, 1], ticks=[0, 1], tick_labels=["0", "1"])
    plot = (ff.Figure({"x": [0.1, 0.9], "y": [0.1, 0.9]}).add(ff.point(), x="x", y="y")
            .scale(x=axis, y=axis).frame(50, 50, 50, 50)
            .add(ff.sig_bracket(hook=32, hook_unit="pt", offset_pt=36, text="Note", text_dx=4),
                 x=ff.val(0.5), y=ff.val(0.2), y2=ff.val(0.8)))
    # The annotation and the bracket have identical text but move independently.
    note = ff.text(content="Note", id="note", dx=18, dy=3)
    plot.add(note, x=ff.val(0.5), y=ff.val(0.5)).resolve()
    with pytest.raises(ResolveError, match="bracket crosses the text 'Note'"):
        plot.add(note, x=ff.val(0.5), y=ff.val(0.8)).resolve()


def test_value_columns_follow_rows_and_leave_room_for_a_legend() -> None:
    data = {"row": ["A", "B", "C"], "n": [0.6, 0.1, 0.4], "note": ["High", "Low", "Middle"],
            "team": ["Red", "Red", "Blue"]}
    for order in (["A", "B", "C"], ["C", "A", "B"]):
        plot = (ff.Figure(data, y="row").add(ff.point(), key="row", x="n", color="team")
                .add(ff.text(align="left", format=".0%"), text="n")
                .add(ff.text(align="left"), text="note")
                .scale(y=ff.band(order)).guide(legend="color", orient="right"))
        doc = plot.resolve()
        locations = {run.text: (t.e, t.f) for run, t, _, _ in _placed_items(doc.root) if isinstance(run, GlyphRun)}
        for row, value, label in zip(data["row"], data["n"], data["note"], strict=True):
            x, y = locations[format(value, ".0%")]
            assert (y, locations[label][1]) == pytest.approx((locations[row][1],) * 2)
            assert x < locations[label][0] < locations["Red"][0]
        ff.check(doc, overlaps=True, trimmed=True)


# --- colors and panels -------------------------------------------------------------------

def _legend(doc: Document) -> dict[str, RGB]:
    out, swatch = {}, None
    for group, item in _walk(doc.root):
        if group.role == "legend" and isinstance(item, Path):
            swatch = item.fill or item.stroke.color
        elif group.role == "legend" and isinstance(item, GlyphRun) and swatch is not None:
            out[item.text], swatch = swatch, None
    return out


def _colored(doc: Document) -> dict[str, tuple[tuple[float, float], RGB]]:
    symbols = {symbol.id: symbol.path.fill for symbol in doc.symbols}
    return {key: (place, symbols[item.symbol_id]) for _, item in _walk(doc.root) if isinstance(item, Markers)
            for key, place in zip(item.keys, item.positions, strict=True)}


@pytest.mark.parametrize("order", ["as found", "declared"])
@pytest.mark.parametrize("kind", _GROUPS)
def test_a_color_is_its_own_in_the_legend_and_on_its_bar(kind: str, order: str) -> None:
    colors = _GROUPS[kind]
    cells = [(place, color) for color in colors for place in ("left", "right")]
    rows = [cells[i] for i in (3, 0, 5, 2, 1, 4) if i < len(cells)]
    for frame in (dict, pd.DataFrame):
        data = {"id": [f"r{i}" for i in range(len(rows))], "g": [place for place, _ in rows], "c": [color for _, color in rows],
                "v": [2.0 + i for i in range(len(rows))], "n": [10.0 * i for i in range(len(rows))]}
        plot = ff.Figure(frame(data))
        if order == "declared":
            plot = plot.scale(color=ff.categorical("c", levels=list(map(str, reversed(colors)))))
        point = {"key": "id", "y": "v", "color": "c"}
        for doc in (
            plot.add(ff.point(), x="n", **point).resolve(),
            plot.add(ff.bar(), x="g", y="v", color="c").add(ff.point(), x="g", **point).resolve(),
            plot.add(ff.point(), x="n", **point).facet("g").resolve(),
        ):
            legend, drawn = _legend(doc), _colored(doc)
            assert set(legend) == set(map(str, colors)) and len(set(legend.values())) == len(colors)
            assert all(drawn[f"r{i}"][1] == legend[str(color)] for i, (_, color) in enumerate(rows))
            bars = {group.id: item for group, item in _walk(doc.root)
                    if isinstance(item, Path) and group.role == "mark" and "/" in group.id and item.fill}
            frames = {group.id: item for group, item in _walk(doc.root)
                      if isinstance(item, Path) and group.id.startswith("frame/")}
            for i, (place, color) in enumerate(rows):
                (x, _), _ = drawn[f"r{i}"]
                if bars:
                    bar = bars[f"{place}/{color}"]
                    assert min(bar.points[::2]) < x < max(bar.points[::2]) and bar.fill == legend[str(color)]
                if frames:
                    frame_x = frames[f"frame/{place}"].points[::2]
                    assert min(frame_x) < x < max(frame_x)
        doc = plot.add(ff.bar(stack=True), x="g", y="v", color="c").resolve()
        ticks, legend = _ticks(doc, "y"), _legend(doc)
        one = (ticks["0"] - ticks["5"]) / 5
        stacks = {group.id: item for group, item in _walk(doc.root)
                  if isinstance(item, Path) and group.role == "mark" and "/" in group.id and item.fill}
        for i, (place, color) in enumerate(rows):
            part = stacks[f"{place}/{color}"]
            assert max(part.points[1::2]) - min(part.points[1::2]) == pytest.approx((2.0 + i) * one, abs=1.5)
            assert part.fill == legend[str(color)]


@pytest.mark.parametrize("spelled", ["color", "dodge", "mixed"])
@pytest.mark.parametrize("signs", ["positive", "mixed"])
@pytest.mark.parametrize("axis", ["x", "y"])
def test_error_bars_stand_on_their_own_bars(axis: str, signs: str, spelled: str) -> None:
    down = -1.0 if signs == "mixed" else 1.0
    data = {"id": list("abcdefgh"), "arm": list("ppppqqqq"), "drug": list("uuwwuuww"),
            "v": [2.0, 4.0, 5.0 * down, 7.0 * down, 3.0, 5.0, 6.0 * down, 8.0 * down]}
    mean, other = ff.summary("v", ["arm", "drug"], error="range"), "y" if axis == "x" else "x"
    bars = {"color": "drug"} if spelled == "color" else {"color": "drug", "dodge": "drug"}
    marks = {"color": "drug"} if spelled != "dodge" else {"dodge": "drug"}
    if spelled == "mixed":
        bars, marks = {"color": "drug"}, {"dodge": "drug"}
    for bar, mark in ((bars, marks), (marks, bars)):
        plot = (ff.Figure(data).add(ff.bar(), mean, **{axis: "arm", other: "center"}, **bar)
                .add(ff.segment(), mean, **{axis: "arm", other: "low", f"{other}2": "high"}, **mark)
                .add(ff.point(), mean, **{axis: "arm", other: "center"}, **mark))
        if axis == "y":
            plot = plot.scale(y=ff.band(["p", "q"]))
        doc = plot.resolve()
        side = "xy".index(axis)
        found = [item for group, item in _walk(doc.root) if isinstance(item, Path) and group.role == "mark"]
        middles = sorted(round(sum(set(bar.points[side::2])) / len(set(bar.points[side::2])), 1) for bar in found if bar.fill)
        whiskers = sorted(round(line.points[side], 1) for line in found if not line.fill)
        assert len(middles) == 4
        assert whiskers == pytest.approx(middles, abs=0.2)
        assert sorted(round(place[side], 1) for place in _points(doc).values()) == pytest.approx(middles, abs=0.2)


@pytest.mark.parametrize("first", ["line", "point"])
@pytest.mark.parametrize("blank", [None, "skip"])
def test_a_named_row_is_drawn_or_the_plot_is_refused(first: str, blank: str | None) -> None:
    data = {"id": list("abcde"), "visit": [0, 1, 0, 1, 0], "v": [1, 2, 2, 3, 7],
            "paired": ["Drug", "Drug", "Control", "Control", ""], "arm": ["Drug", "Drug", "Control", "Control", "Pilot"]}
    layers = [(ff.line(), "paired", {}), (ff.point(), "arm", {"key": "id"})]
    plot = ff.Figure(data)
    for mark, color, key in layers if first == "line" else reversed(layers):
        plot = plot.add(mark, x="visit", y="v", color=color, **key)
    for levels in (None, ["Drug", "Control", "Pilot"]):
        doc = _drawn(plot.scale(color=ff.categorical(levels=levels, blank=blank)))
        assert doc is not None or not (blank and levels), "a complete list of groups was refused"
        if doc is not None:
            assert _points(doc).keys() == set("abcde") and set(_legend(doc)) == {"Drug", "Control", "Pilot"}


# --- labels and curves -------------------------------------------------------------------

@pytest.mark.parametrize("start", [0.0, 1e-9, 0.000123, 0.5, 97.3, 12345.0, 999_990.0, 12_345_641.0, 3.1e9, 2.5e13, -12_345_641.0])
def test_a_tick_label_says_where_its_tick_is(start: float) -> None:
    for span in (1e-9, 1e-7, 2.3e-5, 0.004, 0.7, 20.0, 1500.0, 4e5, 7e8, 6e12):
        if span < abs(start) * 1e-9:
            continue
        for count in (2, 3, 5, 10):
            found = ticks(*nice(start, start + span, count), count)
            if len(found) < 2:
                continue
            step = min(b - a for a, b in pairwise(found))
            for tick, label in zip(found, tick_texts(found), strict=True):
                assert abs(float(label) - tick) < step / 100, f"{label} at {tick!r}"


@pytest.mark.parametrize("y", [[99, 90, 75, 50, 25, 10, 1.2, 0.2], [1.2, 2, 4, 9, 30, 45, 80, 99], [5, 9, 6, 8, 7, 6, 9, 8]],
                         ids=["falling", "rising", "flat"])
@pytest.mark.parametrize("y_log", [False, True])
@pytest.mark.parametrize("x_log", [False, True])
def test_a_fitted_line_is_drawn_on_its_fit(x_log: bool, y_log: bool, y: list[float]) -> None:
    x = [1, 10, 25, 50, 75, 90, 99, 100]
    table = ff.table({"x": x, "y": y}, ff.regress("x", "y"))
    (x0, x1), (f0, f1) = (table["x"][0], table["x"][-1]), (table["fit"][0], table["fit"][-1])
    plot = ff.Figure({"id": list("abcdefgh"), "x": x, "y": y}).add(ff.point(), key="id", x="x", y="y")
    plot = plot.add(ff.line(), ff.regress("x", "y"), x="x", y="fit")
    scales = {name: ff.log() for name, log in (("x", x_log), ("y", y_log)) if log}
    doc = _drawn(plot.scale(**scales) if scales else plot)
    if doc is None:
        assert min(f0, f1) <= 0
        return
    places, corners = _points(doc), _corners(doc)
    spots = [(math.log10(v) if x_log else v, places[k][0]) for k, v in zip("abcdefgh", x, strict=True)]
    rises = sorted((math.log10(v) if y_log else v, places[k][1]) for k, v in zip("abcdefgh", y, strict=True))

    def to_page(value: float, ends: list[tuple[float, float]]) -> float:
        (a, at_a), (b, at_b) = ends[0], ends[-1]
        return at_a + (value - a) * (at_b - at_a) / (b - a)

    for value in (1.5, 4, 12, 33, 60, 88, 96, 98.5, 99.7):
        fit = f0 + (value - x0) * (f1 - f0) / (x1 - x0)
        px = to_page(math.log10(value) if x_log else value, spots)
        py = to_page(math.log10(fit) if y_log else fit, rises)
        drawn = next(a[1] + (px - a[0]) * (b[1] - a[1]) / (b[0] - a[0]) for a, b in pairwise(corners) if a[0] <= px <= b[0])
        assert drawn == pytest.approx(py, abs=0.3)


# --- bars, intervals and statistics ------------------------------------------------------

@pytest.mark.parametrize("places", [[0, 0.25, 0.75], [2000, 2005, 2010], [0.1, 0.2, 0.1 + 0.2], [3.0], [1, 2, 3, 3.01]])
@pytest.mark.parametrize("backward", [False, True])
def test_no_bar_on_a_number_or_date_axis_covers_another(places: list[float], backward: bool) -> None:
    base = datetime.datetime(2024, 1, 1)
    dates = [(base + datetime.timedelta(days=place % 100)).isoformat() for place in places]
    ends = [max(places) + 2, min(places) - 2] if backward else None
    for column, scale in ((places, ff.linear(domain=ends)), *(() if backward else ((dates, ff.temporal()),))):
        data = {"p": column, "v": [80 - i for i in range(len(places))]}
        plot = ff.Figure(data).add(ff.bar(), x="p", y="v").scale(x=scale)
        two = ff.Figure(data | {"q": [place + 0.03 for place in places]}).add(ff.bar(), x="p", y="v").add(
            ff.bar(fill="#cc0000"), x="q", y="v").scale(x=scale) if column is places and len(places) == 3 else plot
        for made in (plot, two):
            spans = sorted((min(bar.points[::2]), max(bar.points[::2])) for group, bar in _walk(made.resolve().root)
                           if isinstance(bar, Path) and group.role == "mark")
            assert all(right - left > 0.5 for left, right in spans)
            assert all(end <= start + _NEAR for (_, end), (start, _) in pairwise(spans))


@pytest.mark.parametrize("axis", ["x", "y"])
@pytest.mark.parametrize("means", [(1, 2), (1, -2), (-1, -2), (0, 1), (0, 0)])
def test_no_interval_covers_another(axis: str, means: tuple[float, float]) -> None:
    data = {"visit": ["a"] * 6, "arm": ["u"] * 3 + ["w"] * 3,
            "v": [mean + shift for mean, reach in zip(means, (1, 3), strict=True) for shift in (-reach, 0, reach)]}
    mean, other = ff.summary("v", ["visit", "arm"], error="range"), "y" if axis == "x" else "x"
    plot = ff.Figure(data).add(ff.bar(), mean, **{axis: "visit", other: "center"}, color="arm").add(
        ff.segment(), mean, **{axis: "visit", other: "low", f"{other}2": "high"}, color="arm")
    first, second = (item.points["xy".index(axis)] for group, item in _walk(plot.resolve().root)
                     if isinstance(item, Path) and group.role == "mark" and not item.fill)
    assert abs(first - second) > 5


@pytest.mark.parametrize("unit", [1e-9, 0.001, 0.1, 1.0, 10.0, 1e6])
def test_statistics_do_not_depend_on_the_unit(unit: float) -> None:
    readings = [1, 2, 4, 4, 5, 6, 6, 8, 9, 14, 3, 7]
    for shift in (0, 100):
        whole, data = ({"g": ["a"] * 12, "v": [(value + shift) * by for value in readings]} for by in (1, unit))
        for output, names in (("stats", ("q1", "median", "q3", "lo", "hi")), ("outliers", ("value",))):
            spec = ff.box_stats("v", "g", ["a"], output=output)
            for name in names:
                assert ff.table(data, spec)[name] == pytest.approx([v * unit for v in ff.table(whole, spec)[name]])
        assert ff.table(data, ff.bin("v", width=2 * unit))["count"] == ff.table(whole, ff.bin("v", width=2))["count"]


@pytest.mark.parametrize("unit", [0.1, 0.2, 0.3, 0.7, 1 / 12, 1.0])
def test_the_risk_table_counts_everyone_followed_until_its_time(unit: float) -> None:
    steps = [2, 4, 6, 6, 10, 3, 7, 7, 9]
    for times, ticks_at in (([n * unit for n in steps], [sum([unit] * n) for n in range(11)]),
                            ([sum([unit] * n) for n in steps], [n * unit for n in range(11)])):
        plot = ff.Figure({"t": times, "died": [1, 1, 1, 0, 0, 1, 0, 1, 0]}).survival("t", "died", at_risk=True)
        doc = plot.scale(x=ff.linear(domain=[0, 10.5 * unit], ticks=ticks_at, tick_labels=[f"t{n}" for n in range(11)])).resolve()
        counts = [item.text for group, item in _walk(doc.root)
                  if group.id == "at-risk" and isinstance(item, GlyphRun) and item.text.isdigit()]
        assert counts == [str(sum(step >= n for step in steps)) for n in range(11)]


@pytest.mark.parametrize("band", [False, True])
def test_a_fit_over_ordered_numbers_keeps_a_number_axis(band: bool) -> None:
    doses = pd.Categorical([1.0, 2.0, 10.0], ordered=True)
    plot = ff.Figure(pd.DataFrame({"id": list("abc"), "dose": doses, "r": [1.0, 2.0, 10.0]})).add(
        ff.point(), key="id", x="dose", y="r").regression("dose", "r", band=band)
    doc = plot.resolve()
    places = _points(doc)
    (x0, y0), (x1, y1), (x2, y2) = (places[key] for key in "abc")
    assert (x1 - x0) / (x2 - x0) == pytest.approx(1 / 9, abs=1e-3) and (y1 - y0) / (y2 - y0) == pytest.approx(1 / 9, abs=1e-3)
    assert _drawn(plot.scale(x=ff.band(["1.0", "2.0", "10.0"]))) is None


@pytest.mark.parametrize("other", [["C", "D", "C", "D"], ["C", "C", "C", "C"], ["A", "A", "D", "D"]])
@pytest.mark.parametrize("scale", [{}, {"levels": ["A", "B"]}, {"levels": ["A", "B"], "blank": "skip"}])
def test_no_group_loses_its_color_and_its_name(other: list[str], scale: dict[str, object]) -> None:
    data = {"x": [1, 2, 1, 2], "y": [1, 2, 3, 4], "arm": list("AABB"), "other": other}
    plot = ff.Figure(data).add(ff.line(), x="x", y="y", color="arm")
    colored = plot.add(ff.point(), x="x", y="y", color="other")
    assert _drawn(colored.scale(color=ff.categorical(**scale))) is None
    doc = colored.scale(color=ff.categorical(levels=["A", "B", "C", "D"])).resolve()
    assert set(_legend(doc)) == set("ABCD")
    if "A" not in other:  # a layer of one chosen color needs no legend
        assert _drawn(plot.add(ff.point(fill="#64748b"), x="x", y="y", color="other")) is not None


# --- numbers that only rounding sets apart ----------------------------------------------

_NOISY = [(0.3, 0.1 + 0.2), (0.3, 45.3 - 45.0), (0.1, 2024.5 - 2024.4), (1.1, 1.1 + 1e-15), (3.0, 3.0000000000000004)]


@pytest.mark.parametrize("pair", _NOISY)
def test_numbers_that_only_rounding_sets_apart_are_one(pair: tuple[float, float]) -> None:
    def tables(a: float, b: float) -> list[object]:
        data = {"x": [a, b, a, b, 9.0, 9.5], "y": [1.0, 2.0, 4.0, 8.0, 3.0, 5.0], "died": [0, 1, 1, 0, 1, 0]}
        specs = (ff.survival("x", "died"), ff.summary("y", "x", error="range"), ff.regress("x", "y"), ff.bin("x", width=a),
                 ff.smooth("loess", "x", "y"))
        found = []
        for spec in specs:
            made = ff.table(data, spec)
            made.pop("row", None)
            found.append(made)
        return found

    rounded, noisy = tables(pair[0], pair[0]), tables(*pair)
    for whole, other in zip(rounded, noisy, strict=True):
        assert whole.keys() == other.keys()
        for name in whole:
            assert len(whole[name]) == len(other[name]), name
            if isinstance(whole[name][0], (int, float)):
                assert other[name] == pytest.approx(whole[name], rel=1e-9), name


def test_long_whole_numbers_stay_apart() -> None:
    names = [1234567890123.0, 1234567890124.0]
    assert ff.table({"who": names, "v": [1.0, 2.0]}, ff.summary("v", "who", error="none"))["who"] == names


@pytest.mark.parametrize("steps", [12, 24, 60, 7, 365, 1000, 3])
@pytest.mark.parametrize("start", [0, 5, -4])
def test_a_bin_holds_the_same_readings_in_any_unit(steps: int, start: int) -> None:
    whole = [start + n for n in range(13)] * 2
    counts = ff.table({"v": whole}, ff.bin("v", width=1, start=start))["count"]
    assert counts == [2] * 13
    for data in ([v / steps for v in whole], [v * (1 / steps) for v in whole], [sum([1 / steps] * abs(v)) * (-1) ** (v < 0) for v in whole]):
        for options in ({"width": 1 / steps}, {"width": 1 / steps, "start": start / steps}):
            assert ff.table({"v": data}, ff.bin("v", **options))["count"] == counts, options
        assert ff.table({"v": data}, ff.bin("v", count=12))["count"] == [2] * 11 + [4]


@pytest.mark.parametrize("minutes", [1, 2, 7, 60, 1440, 100000])
def test_bars_at_dates_do_not_cover_each_other(minutes: int) -> None:
    times = [datetime.datetime(2026, 12, 1, 9) + datetime.timedelta(minutes=minutes * i) for i in range(6)]
    doc = ff.Figure({"t": [at.isoformat() for at in times], "v": [1, 5, 2, 7, 3, 9]}).add(ff.bar(), x="t", y="v").scale(
        x=ff.temporal()).resolve()
    spans = sorted((min(bar.points[::2]), max(bar.points[::2])) for group, bar in _walk(doc.root)
                   if isinstance(bar, Path) and group.role == "mark")
    assert all(end <= start + _NEAR for (_, end), (start, _) in pairwise(spans))


@pytest.mark.parametrize("base", [[0.3, 0.1 + 0.2], ["1", "1.0"], ["2024-01-01", "2024-01-01T00:00:00"]])
@pytest.mark.parametrize("stack", [True, "percent"])
def test_parts_at_one_number_are_one_stack(base: list[object], stack: object) -> None:
    scale = ff.temporal() if base[0] == "2024-01-01" else ff.linear()
    doc = ff.Figure({"x": base, "v": [1, 3], "g": ["a", "b"]}).add(ff.bar(stack=stack), x="x", y="v", color="g").scale(x=scale).resolve()
    first, second = sorted((min(bar.points[1::2]), max(bar.points[1::2])) for group, bar in _walk(doc.root)
                           if isinstance(bar, Path) and group.role == "mark")
    assert first[1] == pytest.approx(second[0], abs=_NEAR)


@pytest.mark.parametrize("kind", [str, float])
def test_opposite_bars_part_when_their_intervals_overlap(kind: type) -> None:
    data = {"x": ["a", "a"], "g": ["u", "w"], "v": [kind(3), kind(-5)], "lo": [kind(2), kind(-20)], "hi": [kind(4), kind(10)]}
    doc = ff.Figure(data).add(ff.bar(), x="x", y="v", color="g").add(ff.segment(), x="x", y="lo", y2="hi", color="g").resolve()
    first, second = (item.points[0] for group, item in _walk(doc.root)
                     if isinstance(item, Path) and group.role == "mark" and not item.fill)
    assert abs(first - second) > 5


@pytest.mark.parametrize("backward", [False, True])
def test_each_group_has_the_legend_symbol_of_its_own_layer(backward: bool) -> None:
    data = {"x": [1, 2, 1, 2, 1, 2], "y": [1, 2, 2, 3, 3, 4], "d": ["D", "D", "", "", "", ""],
            "c": ["", "", "C", "C", "", ""], "l": ["", "", "", "", "L", "L"]}
    layers = [(ff.point(shape="M 0 -1 L 1 0 L 0 1 L -1 0 Z"), "d"), (ff.point(), "c"), (ff.line(), "l")]
    plot = ff.Figure(data)
    for mark, column in reversed(layers) if backward else layers:
        plot = plot.add(mark, x="x", y="y", color=column)
    doc = plot.scale(color=ff.categorical(levels=["D", "C", "L"], blank="skip")).resolve()
    symbols = [item.verbs for group, item in _walk(doc.root) if group.id == "legend" and isinstance(item, Path)]
    assert [len(symbols[0]), symbols[1].count("C"), symbols[2]] == [5, 4, ("M", "L")]


@pytest.mark.parametrize("unit", [1, 0.1, 1 / 12, 1 / 365.25, 7])
@pytest.mark.parametrize("entry", [0, 45, 2020])
def test_survival_follows_the_textbook_when_times_are_differences(unit: float, entry: int) -> None:
    for seed in range(20):
        draw = random.Random(seed)
        steps = [draw.randint(1, 30) for _ in range(25)]
        died = [draw.randint(0, 1) for _ in steps]
        made = ff.table({"t": [(entry + n * unit) - entry for n in steps], "died": died}, ff.survival("t", "died"))
        share, expected = 100.0, {0: (100.0, 25)}
        for time in sorted(set(steps)):
            at_risk = sum(step >= time for step in steps)
            share *= 1 - sum(step == time and event for step, event in zip(steps, died, strict=True)) / at_risk
            expected[time] = share, at_risk
        found = {round(time / unit): place for time, *place in zip(made["time"], made["survival"], made["at_risk"], strict=True)}
        assert found.keys() >= {step for step, event in zip(steps, died, strict=True) if event}
        for time, (value, at_risk) in found.items():
            assert (value, at_risk) == (pytest.approx(expected[time][0]), expected[time][1])


@pytest.mark.parametrize("origin", [0, 45, 2024, 1e6, 1700000000, 1700000000000])
@pytest.mark.parametrize("step", [0.01, 0.5, 1, 60, 1000])
def test_readings_far_from_zero_stay_apart(origin: float, step: float) -> None:
    times = [origin + i * step for i in range(12)]
    if min(b - a for a, b in pairwise(times)) < step * 0.9:
        pytest.skip("the numbers themselves cannot hold this step")
    data = {"id": [str(i) for i in range(12)], "t": times, "v": [float(i % 5) for i in range(12)]}
    places = _points(ff.Figure(data).add(ff.point(), key="id", x="t", y="v").resolve())
    left, right = places["0"][0], places["11"][0]
    for i in range(12):
        assert places[str(i)][0] == pytest.approx(left + (right - left) * i / 11, abs=0.02)
    assert ff.table(data, ff.summary("v", "t", error="none"))["n"] == [1] * 12


def test_whole_numbers_are_binned_exactly() -> None:
    for origin in (0, 1700000000, 1700000000000):
        whole = [origin + i for i in (0, 999, 1001, 1999, 2001, 2500)]
        assert ff.table({"t": whole}, ff.bin("t", width=1000, start=origin))["count"] == [2, 2, 2]
        spread = ff.table({"v": [origin + i for i in (0, 1, 2, 3, 10)], "g": ["a"] * 5}, ff.box_stats("v", "g", ["a"], output="outliers"))
        assert spread["value"] == [origin + 10]


@pytest.mark.parametrize(("origin", "step"), [(0, 0.1), (1000000, 0.1), (1700000000, 0.1), (1700000000000, 1), (45, 10)])
def test_box_limits_do_not_depend_on_where_the_numbers_start(origin: float, step: float) -> None:
    rng, limits = random.Random(4), ff.box_stats("v", "g", ["a"], output="outliers")
    for _ in range(60):
        steps = [rng.randint(0, 8) for _ in range(rng.randint(5, 12))] + [rng.randint(9, 40)]
        counts = [ff.table({"v": [first + i * step for i in steps], "g": ["a"] * len(steps)}, limits)["value"]
                  for first in (0, origin)]
        assert len(counts[0]) == len(counts[1])


def test_bars_at_seconds_do_not_cover_each_other() -> None:
    start = datetime.datetime(2025, 1, 1)
    times = [(start + datetime.timedelta(seconds=s)).isoformat() for s in (0, 0.5, 60, 300, 600)]
    doc = ff.Figure({"t": times, "v": [2, 5, 3, 4, 1]}).add(ff.bar(), x="t", y="v").scale(x=ff.temporal()).resolve()
    spans = sorted((min(bar.points[::2]), max(bar.points[::2])) for group, bar in _walk(doc.root)
                   if isinstance(bar, Path) and group.role == "mark")
    assert all(end <= start + _NEAR for (_, end), (start, _) in pairwise(spans))


def test_the_legend_tells_hollow_points_from_filled_ones() -> None:
    data = {"x": [1, 2, 1, 2], "y": [1, 2, 2, 3], "t": ["T", "T", "", ""], "c": ["", "", "C", "C"]}
    doc = ff.Figure(data).add(ff.point(hollow=True), x="x", y="y", color="t").add(ff.point(), x="x", y="y", color="c").scale(
        color=ff.categorical(levels=["T", "C"], range=["#000000", "#000000"], blank="skip")).resolve()
    hollow, filled = (item for group, item in _walk(doc.root) if group.id == "legend" and isinstance(item, Path))
    assert hollow.fill != filled.fill and hollow.stroke is not None


_TRIANGLE = "M -1 1 L 0 -1 L 1 1 Z"


@pytest.mark.parametrize("theme", ["nature", "nejm"])
@pytest.mark.parametrize("orient", ["right", "top", "top-grid", "bottom-grid"])
@pytest.mark.parametrize(("first", "second"), [
    (ff.point(hollow=True), ff.point()),
    (ff.point(hollow=True, stroke_color="#ff8800"), ff.point(hollow=True, stroke_color="#0000ff")),
    (ff.point(shape=_TRIANGLE), ff.point()),
    (ff.point(stroke_color="#ff8800", stroke_width=2.0), ff.point(stroke_width=0.0)),
    (ff.line(dash=[3, 2]), ff.line()),
    (ff.line(), ff.point(hollow=True)),
], ids=["hollow", "outlines", "shape", "ring", "dash", "mixed"])
def test_a_legend_symbol_looks_like_its_group(theme: str, orient: str, first: ff.Mark, second: ff.Mark) -> None:
    data = {"x": [1, 2, 1, 2], "y": [1, 2, 2, 3], "t": ["T", "T", "", ""], "c": ["", "", "C", "C"]}
    plot = ff.Figure(data).add(first, x="x", y="y", color="t").add(second, x="x", y="y", color="c")
    doc = plot.scale(color=ff.categorical(levels=["T", "C"], range=["#000000", "#000000"], blank="skip")).guide(
        legend="color", orient=orient).size(5, 5).frame(left=60, top=80, right=80, bottom=80).theme(theme).resolve()
    symbols = {symbol.id: symbol.path for symbol in doc.symbols}
    drawn = [symbols[item.symbol_id] if isinstance(item, Markers) else item for group, item in _walk(doc.root)
             if group.role == "mark" and isinstance(item, Markers | Path)]
    shown = [item for group, item in _walk(doc.root) if group.id.startswith("legend") and isinstance(item, Path)]

    def look(path: Path) -> tuple[object, ...]:
        stroke = path.stroke
        line = path.fill is None and len(path.verbs) == 2
        return len(path.verbs), path.fill, stroke and (stroke.color, stroke.dash, line or stroke.width)

    assert [look(path) for path in shown] == [look(path) for path in drawn]


def test_a_layer_without_groups_does_not_hide_the_groups_of_the_next() -> None:
    data = {"x": [1, 2], "y": [1, 2], "a": ["", ""], "b": ["u", "w"]}
    doc = ff.Figure(data).add(ff.point(), x="x", y="y", color="a").add(ff.point(), x="x", y="y", color="b").scale(
        color=ff.categorical(blank="skip")).resolve()
    assert list(_legend(doc)) == ["u", "w"]


@pytest.mark.parametrize("size", [(89, 50), (89, 60), (120, 80), (183, 120)])
@pytest.mark.parametrize("dpi", [300, 350, 600])
def test_a_png_has_the_pixels_of_its_printed_size(size: tuple[float, float], dpi: int) -> None:
    png = ff.to_png(ff.Figure({"x": [1, 2], "y": [1, 2]}).add(ff.point(), x="x", y="y").size(*size, "mm"), dpi=dpi)
    assert struct.unpack(">II", png[16:24]) == tuple(round(length / 25.4 * dpi) for length in size)


@pytest.mark.parametrize("seed", range(8))
def test_a_contour_never_leaves_the_grid_cells_its_level_crosses(seed: int) -> None:
    rng = random.Random(seed)
    z = {(x, y): rng.uniform(0, 1) + math.sin(x) * math.cos(y) for x in range(8) for y in range(6)}
    data = {"x": [x for x, _ in z], "y": [y for _, y in z], "z": list(z.values())}
    doc = ff.Figure(data).add(ff.line(), ff.contour(x="x", y="y", z="z", levels=[0.2, 0.6]), x="x", y="y", color="level").scale(
        x=ff.linear(domain=[0, 7]), y=ff.linear(domain=[0, 5])).resolve()
    left, right = _ticks(doc, "x")["0"], _ticks(doc, "x")["7"]
    edges = 0
    for group, item in _walk(doc.root):
        if group.role == "mark" and isinstance(item, Path):
            for a, b in pairwise(item.points[::2]):
                assert abs(b - a) <= (right - left) / 7 + _NEAR
                edges += 1
    assert edges > 40


@pytest.mark.parametrize("seed", range(60))
def test_another_group_does_not_change_a_curve(seed: int) -> None:
    rng = random.Random(seed)
    years = [2020 + rng.randint(1, 400) / 366 for _ in range(12)]
    own = [(year + rng.randint(1, 6) / 12 - year) * 12 for year in years]
    events = [rng.randint(0, 1) for _ in own]
    alone = {"t": own, "e": events, "arm": ["a"] * 12}
    curve = ff.survival("t", "e", "arm")
    first = ff.table(alone, curve)
    assert max(first["at_risk"]) == 12 and len(first["time"]) <= 7
    near = [time * (1 + rng.uniform(-3, 3) * 1e-11) for time in own]
    for more in ([0.5], [60.0, 61.0], [1e-3, 9000.0], near):
        both = ff.table({"t": own + more, "e": events + [1] * len(more), "arm": ["a"] * 12 + ["b"] * len(more)}, curve)
        rows = [i for i, arm in enumerate(both["arm"]) if arm == "a"]
        for name in ("survival", "at_risk", "events"):
            assert [both[name][i] for i in rows] == first[name]


def test_groups_do_not_join_into_one_line() -> None:
    data = {"d": [1, 1, 3, 3, 2, 2, 4, 4], "arm": list("aaaabbbb"), "v": [1, 2, 3, 4, 9, 8, 7, 6]}
    both = ff.summary("v", ["d", "arm"], error="none")
    with pytest.raises(ResolveError) as caught:
        ff.Figure(data).add(ff.line(), both, x="d", y="center").resolve()
    assert "map color='arm'" in str(caught.value.__cause__)
    assert len(_legend(ff.Figure(data).add(ff.line(), both, x="d", y="center", color="arm").resolve())) == 2
    named = {"d": [1, 1, 2, 2, 3, 3], "name": list("xxyyzz"), "v": [1, 2, 3, 4, 5, 6]}
    ff.Figure(named).add(ff.line(), ff.summary("v", ["d", "name"], error="none"), x="d", y="center").resolve()


@pytest.mark.parametrize("orient", ["right", "top"])
def test_titles_come_from_the_layers_that_draw(orient: str) -> None:
    data = {"hours": [1, 2], "baseline": [1, 2], "days": [3, 4], "response": [5, 6], "old": ["", ""], "arm": ["u", "w"]}
    doc = ff.Figure(data).add(ff.point(), x="hours", y="baseline", color="old").add(
        ff.point(), x="days", y="response", color="arm").scale(color=ff.categorical(blank="skip")).guide(
        legend="color", orient=orient).resolve()
    shown = {item.text for _, item in _walk(doc.root) if isinstance(item, GlyphRun)}
    assert {"days", "response"} <= shown and not {"hours", "baseline", "old"} & shown
    assert ("arm" in shown) == (orient == "right")


def test_a_group_of_one_value_shows_in_its_color() -> None:
    data = {"x": [1, 2, 3, 4], "y": [1, 2, 3, 4], "g": list("AABC")}
    lines = ff.Figure(data).add(ff.line(), x="x", y="y", color="g")
    lines.add(ff.point(), x="x", y="y", color="g").resolve()
    with pytest.raises(ResolveError) as caught:
        lines.add(ff.point(), x="x", y="y").resolve()
    assert "in the same color" in str(caught.value.__cause__)


def test_facet_labels_may_not_overlap() -> None:
    data = {"x": [1, 2, 3, 1, 2, 3], "y": [0.53, 0.54, 0.9, 0.1, 0.5, 0.9], "p": list("aaabbb"), "id": list("123456")}
    plot = ff.Figure(data).add(ff.point(), key="id", x="x", y="y").facet("p", cols=2)
    plot.add(ff.text(size=4, dy=-6), key="id", x="x", y="y", text="y").resolve()
    with pytest.raises(ResolveError) as caught:
        plot.add(ff.text(size=45, dy=-8), key="id", x="x", y="y", text="y").resolve()
    assert "would run into" in str(caught.value.__cause__)


@pytest.mark.parametrize("other", ["bar", "point", "text", "rule"])
@pytest.mark.parametrize("horizontal", [False, True])
def test_a_bar_past_its_axis_is_refused_next_to_any_layer(other: str, horizontal: bool) -> None:
    data = {"arm": ["pre"], "v": [160], "later": ["post"], "w": [50]}
    x, y, value, size = ("v", "arm", "x", "w") if horizontal else ("arm", "v", "y", "w")
    level = {"x": size, "y": "later"} if horizontal else {"x": "later", "y": size}
    axes = {"x": ff.band(["pre", "post"]), "y": ff.linear(domain=[0, 100])}
    plot = ff.Figure(data).add(ff.bar(), x=x, y=y)
    if other == "rule":
        plot = plot.add(ff.rule(), **{value: ff.val(50)})
    elif other == "text":
        plot = plot.add(ff.text(content="n"), **{key: ff.val(data[name][0]) for key, name in level.items()})
    else:
        plot = plot.add(getattr(ff, other)(), **level)
    plot = plot.scale(**(dict(zip("xy", reversed(axes.values()), strict=True)) if horizontal else axes)).frame(
        left=50, right=20, top=20, bottom=50)
    with pytest.raises(ResolveError) as caught:
        plot.resolve()
    assert "160" in str(caught.value.__cause__) and "outside" in str(caught.value.__cause__)


@pytest.mark.parametrize("theme", ["house", "publication", "presentation", "monochrome", "nejm"])
def test_filled_and_hollow_dots_differ_in_every_theme(theme: str) -> None:
    data = {"x": [1, 2], "y": [1, 2], "u": ["a", "a"], "X": [3, 4], "Y": [3, 4], "w": ["b", "b"]}
    doc = ff.Figure(data).add(ff.point(hollow=True), x="x", y="y", color="u").add(ff.point(), x="X", y="Y", color="w").scale(
        color=ff.categorical(levels=["a", "b"], range=["#000000", "#000000"])).theme(theme).resolve()
    symbols = {symbol.id: symbol.path.fill for symbol in doc.symbols}
    fills = {symbols[item.symbol_id] for _, item in _walk(doc.root) if isinstance(item, Markers)}
    assert len(fills) == 2 and not ({None, RGB(1.0, 1.0, 1.0)} >= fills)


@pytest.mark.parametrize("orient", ["right", "top", "top-grid", "bottom-grid"])
@pytest.mark.parametrize("dash", [[10, 4], [4, 2], [8, 3, 2, 3], [30], [2, 9]])
def test_a_legend_line_shows_the_gaps_of_its_dash(orient: str, dash: list[float]) -> None:
    data = {"x": [1, 2], "y": [1, 2], "u": ["a", "a"], "X": [1, 2], "Y": [3, 4], "w": ["b", "b"]}
    doc = ff.Figure(data).add(ff.line(dash=dash), x="x", y="y", color="u").add(ff.line(), x="X", y="Y", color="w").guide(
        legend="color", orient=orient).scale(color=ff.categorical(levels=["a", "b"])).frame(
        left=50, right=50, top=50, bottom=60).resolve()
    dashes = []
    for group, item in _walk(doc.root):
        if group.role == "legend" and isinstance(item, Path) and item.stroke and item.stroke.dash:
            length = item.points[2] - item.points[0]
            drawn = item.stroke.dash if len(item.stroke.dash) % 2 == 0 else item.stroke.dash * 2
            assert sum(drawn) < length + _NEAR
            dashes.append(drawn)
    assert len(dashes) == 1


@pytest.mark.parametrize("start", [0, 1_700_000_000_000])
def test_the_risk_table_counts_the_curve(start: int) -> None:
    times = [start + step for step in (1, 2, 3, 4)]
    plot = ff.Figure({"t": times, "e": [1, 1, 1, 1]}).survival("t", "e", at_risk=True).scale(
        x=ff.linear(domain=[start, start + 4], ticks=times, tick_labels=["a", "b", "c", "d"])).frame(
        left=80, right=20, top=20, bottom=80)
    group = next(group for group, _ in _walk(plot.resolve().root) if group.id == "at-risk")
    assert [item.text for _, item in group.items if isinstance(item, GlyphRun) and item.text.isdigit()] == ["4", "3", "2", "1"]


@pytest.mark.parametrize("mark", ["line", "area"])
@pytest.mark.parametrize("channels", [{}, {"color": "arm"}, {"detail": "arm"}])
def test_a_path_never_joins_two_patients(mark: str, channels: dict[str, str]) -> None:
    data = {"time": [1, 1, 3, 3, 2, 2, 4, 4], "arm": ["A"] * 8, "patient": list("ppppqqqq"), "v": [2, 3, 4, 5, 9, 8, 11, 12]}
    each = ff.summary("v", ["time", "arm", "patient"], error="range")
    if mark == "area" and "detail" in channels:
        pytest.skip("an area is split by color")
    drawn = {"x": "time", "y": "low", "y2": "high"} if mark == "area" else {"x": "time", "y": "center"}
    with pytest.raises(ResolveError) as caught:
        ff.Figure(data).add(getattr(ff, mark)(), each, **drawn, **channels).resolve()
    assert "one path" in str(caught.value.__cause__)
    split = {"color": "patient"} if mark == "area" else {"color": "arm", "detail": "patient"}
    ff.Figure(data).add(getattr(ff, mark)(), each, **drawn, **split).resolve()


@pytest.mark.parametrize("cap", [0, 4])
def test_an_interval_shows_a_single_reading_only_with_a_cap(cap: float) -> None:
    data = {"d": [1, 1, 2, 2, 1], "arm": list("aaaab"), "v": [1, 2, 3, 4, 7]}
    each, drawn = ff.summary("v", ["d", "arm"], error="range"), {"x": "d", "y": "low", "y2": "high", "color": "arm"}
    plot = ff.Figure(data).add(ff.area(), each, **drawn).add(ff.segment(cap=cap), each, **drawn)
    if cap:
        plot.resolve()
        return
    with pytest.raises(ResolveError) as caught:
        plot.resolve()
    assert "at least two" in str(caught.value.__cause__)


@pytest.mark.parametrize("names", [("Control", "Control "), (" Control", "Control "), ("Drug", " ")])
def test_group_names_that_differ_only_by_spaces_are_refused(names: tuple[str, str]) -> None:
    data = {"x": [1, 2, 3, 4], "y": [1, 2, 3, 4], "e": [1, 0, 1, 1], "g": [*names] * 2, "id": list("1234")}
    dots = ff.Figure(data).add(ff.point(), key="id", x="x", y="y")
    for plot in (
        ff.Figure(data).add(ff.point(), x="x", y="y", color="g"), ff.Figure(data).add(ff.point(), x="g", y="y"),
        ff.Figure(data).survival("x", "e", "g", at_risk=True), dots.facet("g", cols=2),
    ):
        with pytest.raises(ResolveError) as caught:
            plot.resolve()
        assert "spaces" in str(caught.value.__cause__) or "printable" in str(caught.value.__cause__)


@pytest.mark.parametrize("horizontal", [False, True])
def test_a_band_moves_with_its_dodged_points(horizontal: bool) -> None:
    data = {"visit": list("aabbcc") * 2, "arm": list("ABABAB") * 2, "v": [1, 4, 2, 5.7, 3, 5, 1.4, 4.4, 2.4, 6.3, 3.4, 5.4]}
    each = ff.summary("v", ["visit", "arm"], error="range")
    band = {"x": "low", "x2": "high", "y": "visit"} if horizontal else {"x": "visit", "y": "low", "y2": "high"}
    dots = {"x": "center", "y": "visit"} if horizontal else {"x": "visit", "y": "center"}
    doc = ff.Figure(data).add(ff.area(), each, **band, color="arm").add(
        ff.point(), each, **dots, color="arm", dodge="arm").resolve()
    marks = [item for group, item in _walk(doc.root) if group.role == "mark"]
    side = 1 if horizontal else 0
    bands = [{round(at, 3) for at in item.points[side::2]} for item in marks if isinstance(item, Path)]
    points = [{round(at[side], 3) for at in item.positions} for item in marks if isinstance(item, Markers)]
    assert sorted(map(sorted, bands)) == sorted(map(sorted, points)) and len(bands) == 2


@pytest.mark.parametrize("orient", ["right", "top", "top-grid", "bottom-grid"])
def test_a_legend_uses_the_symbols_that_tell_the_groups_apart(orient: str) -> None:
    data = {"x": [1, 2], "y": [1, 2], "u": ["Drug"] * 2, "X": [1, 2], "Y": [3, 4], "w": ["Control"] * 2,
            "px": [1, 2], "py": [1, 3], "pg": ["Drug", "Control"]}
    plot = ff.Figure(data).add(ff.line(dash=[4, 2]), x="x", y="y", color="u").add(ff.line(), x="X", y="Y", color="w").add(
        ff.point(), x="px", y="py", color="pg").guide(legend="color", orient=orient).frame(left=50, right=80, top=50, bottom=60)

    def symbols(colors: list[str]) -> list[Path]:
        doc = plot.scale(color=ff.categorical(levels=["Drug", "Control"], range=colors)).resolve()
        return [item for group, item in _walk(doc.root) if group.role == "legend" and isinstance(item, Path)]

    black = symbols(["#000000", "#000000"])
    assert [bool(item.stroke and item.stroke.dash) for item in black] == [True, False]
    assert all(item.fill for item in symbols(["#aa0000", "#0000aa"]))


@pytest.mark.parametrize("theme", ["house", "publication", "presentation", "monochrome", "nejm"])
def test_a_bar_without_a_fill_shows_in_every_theme(theme: str) -> None:
    doc = ff.Figure({"a": ["x", "y"], "v": [1, 2]}).add(ff.bar(fill_opacity=0), x="a", y="v").theme(theme).resolve()
    bars = [item for group, item in _walk(doc.root) if group.role == "mark" and isinstance(item, Path)]
    assert len(bars) == 2 and all(item.stroke and item.stroke.width > 0 for item in bars)


@pytest.mark.parametrize("cap", [0, 4])
@pytest.mark.parametrize("dots", [False, True])
def test_a_legend_names_only_groups_that_show(cap: float, dots: bool) -> None:
    data = {"d": [1, 1, 2, 2, 1], "arm": list("aaaab"), "v": [1, 2, 3, 4, 7]}
    each = ff.summary("v", ["d", "arm"], error="range")
    plot = ff.Figure(data).add(ff.segment(cap=cap), each, x="d", y="low", y2="high", color="arm")
    if dots:
        plot = plot.add(ff.point(), each, x="d", y="center", color="arm")
    if cap or dots:
        plot.resolve()
        return
    with pytest.raises(ResolveError) as caught:
        plot.resolve()
    assert "does not show" in str(caught.value.__cause__)
    plot.guide(legend="none").resolve()


@pytest.mark.parametrize("extra", [{}, {"order": "visit"}, {"detail": "arm"}, {"color": "arm"}])
@pytest.mark.parametrize("raw", [False, True])
def test_a_dodged_line_stays_in_its_group(raw: bool, extra: dict[str, str]) -> None:
    data = {"visit": [1, 1, 2, 2, 3, 3], "arm": ["Drug", "Placebo"] * 3, "v": [1.0, 4, 2, 6, 3, 8]}
    each = [] if raw else [ff.summary("v", ["visit", "arm"], error="none")]
    drawn = {"x": "visit", "y": "v" if raw else "center", "dodge": "arm"}
    doc = ff.Figure(data).add(ff.point(), *each, **drawn, color="arm").add(ff.line(), *each, **drawn, **extra).scale(
        x=ff.band(["1", "2", "3"])).resolve()
    lines = [item for group, item in _walk(doc.root) if group.role == "mark" and isinstance(item, Path)]
    dots = [spot for group, item in _walk(doc.root) if group.role == "mark" and isinstance(item, Markers) for spot in item.positions]
    assert [len(line.points) for line in lines] == [6, 6]
    for line in lines:
        spots = list(zip(line.points[::2], line.points[1::2]))
        assert all(any(abs(x - a) + abs(y - b) < 1e-6 for a, b in dots) for x, y in spots)


def test_a_dodged_line_that_would_join_groups_is_refused() -> None:
    data = {"visit": [1, 1, 2, 2], "arm": ["Drug", "Placebo"] * 2, "v": [1.0, 4, 2, 6], "site": ["x"] * 4}
    plot = ff.Figure(data).add(ff.line(), x="visit", y="v", color="site", dodge="arm", order="visit").scale(x=ff.band(["1", "2"]))
    with pytest.raises(ResolveError) as caught:
        plot.resolve()
    assert "join several groups" in str(caught.value.__cause__)


_VISITS = {"visit": ["Base", "Base", "W1", "W1", "W2", "W2"], "arm": ["Control", "Drug"] * 3,
           "day": [0, 0, 7, 7, 14, 14], "score": [8, 2, 9, 4, 10, 6]}


@pytest.mark.parametrize("more", [{}, {"order": "day"}, {"dodge": "arm"}, {"order": "day", "dodge": "arm"}])
@pytest.mark.parametrize("flip", [False, True])
@pytest.mark.parametrize("base", ["bars", "dots"])
def test_a_plain_line_over_groups_is_drawn_once_for_each(base: str, flip: bool, more: dict[str, str]) -> None:
    place = {"y": "visit", "x": "score"} if flip else {"x": "visit", "y": "score"}
    first = {"color": "arm"} if base == "bars" else {"color": "arm", "dodge": "arm"}
    plot = ff.Figure(_VISITS).add(ff.bar() if base == "bars" else ff.point(), **place, **first)
    lines = [item for item in _items(plot.add(ff.line(), **place, **more).resolve().root, Path) if len(item.points) == 6 and not item.fill]
    assert len(lines) == 2
    along = 1 if flip else 0
    for line in lines:
        steps = [end - start for start, end in itertools.pairwise(line.points[along::2])]
        assert min(steps) > 50 and max(steps) - min(steps) < 1e-6  # one step for each visit


def test_lines_join_pairs_and_patients_who_change_groups() -> None:
    data = {"cell": ["T", "T", "B", "B"] * 2, "arm": ["Control", "Drug"] * 4, "y": [1, 2, 3, 4, 2, 3, 4, 6],
            "pair": ["T a", "T a", "B a", "B a", "T b", "T b", "B b", "B b"], "donor": ["a"] * 4 + ["b"] * 4}
    dots = ff.Figure(data).add(ff.point(), x="cell", y="y", color="arm", dodge="arm")
    crossed = {"visit": ["P1", "P2"] * 2, "arm": ["C", "D", "D", "C"], "patient": ["a", "a", "b", "b"], "y": [3, 5, 4, 6]}
    switched = ff.Figure(crossed).add(ff.point(), x="visit", y="y", color="arm", dodge="arm")
    for more in ({}, {"dodge": "arm"}):
        for plot, x, detail, count in ((dots, "cell", "pair", 4), (switched, "visit", "patient", 2)):
            root = plot.add(ff.line(), x=x, y="y", detail=detail, **more).resolve().root
            spots = {(round(px, 6), round(py, 6)) for marks in _items(root, Markers) for px, py in marks.positions}
            lines = [item for group, item in _walk(root) if group.role == "mark" and isinstance(item, Path)]
            assert len(lines) == count
            for line in lines:
                ends = [round(value, 6) for value in line.points]
                assert {tuple(ends[:2]), tuple(ends[2:])} <= spots and ends[0] != ends[2]
        with pytest.raises(ResolveError) as caught:
            dots.add(ff.line(), x="cell", y="y", detail="donor", **more).resolve()
        assert "join several groups" in str(caught.value.__cause__)


def test_a_line_over_time_ignores_the_order_of_categories() -> None:
    data = {"hour": [0, 1, 2, 3], "night": [f"2026-01-0{n}" for n in range(1, 5)], "stage": ["Wake", "N1", "N2", "N3"]}
    for x, order in (("hour", {"order": "hour"}), ("night", {})):
        stages = ff.Figure(data).add(ff.line(), x=x, y="stage", **order).resolve()
        line, = (item for group, item in _walk(stages.root) if group.role == "mark" and isinstance(item, Path))
        assert list(line.points[::2]) == sorted(line.points[::2])


def _line(figure: ff.FigureBuilder) -> tuple[list[float], list[float]]:
    path = next(item for group, item in _walk(figure.resolve().root)
                if group.role == "mark" and not group.id.startswith("segment") and isinstance(item, Path))
    return [round(x, 6) for x in path.points[::2]], [round(y, 6) for y in path.points[1::2]]


def test_a_line_through_visits_on_y_asks_which_way_it_runs() -> None:
    data = {"visit": ["Base", "Week 4", "Week 8"], "v": [10, 30, 20], "low": [8, 28, 18], "high": [12, 32, 22]}
    plot = ff.Figure(data).scale(y=ff.band(data["visit"]))
    for others in ((), (ff.point(), {"x": "v"}), (ff.point(spread=True), {"x": "v"}), (ff.segment(), {"x": "low", "x2": "high"})):
        def drawn(order: str | None) -> tuple[list[float], list[float]]:
            figure = plot.add(ff.line(), x="v", y="visit", order=order) if order else plot.add(ff.line(), x="v", y="visit")
            return _line(figure.add(others[0], y="visit", **others[1]) if others else figure)

        assert drawn("visit")[1] == sorted(drawn("visit")[1])
        assert drawn("v")[0] == sorted(drawn("v")[0])
        with pytest.raises(ResolveError) as caught:  # x could be a time as well as a reading
            drawn(None)
        assert "map order='v' or order='visit'" in str(caught.value.__cause__)


@pytest.mark.parametrize("dates", [
    ["2025-01-05", "2025-02-02", "2025-03-02"], [datetime.date(2025, month, 5) for month in (1, 2, 3)]])
def test_a_dated_line_keeps_its_order_whatever_is_drawn_over_it(dates: list[object]) -> None:
    data = {"date": dates * 2, "until": dates[1:] + dates[2:] + dates[1:] + dates[2:],
            "stage": ["Mild", "Severe", "Moderate", "Severe", "Mild", "Mild"], "patient": ["P1"] * 3 + ["P2"] * 3}
    where = {"x": "date", "y": "stage", "color": "patient"}
    line = ff.Figure(data).add(ff.line(), **where)
    for figure in (line, line.add(ff.point(), **where), line.add(ff.point(spread=True), **where),
                   line.add(ff.point(), **where, dodge="patient"), line.add(ff.segment(), **where, x2="until"),
                   ff.Figure(data).add(ff.line(), **where, order="date")):
        assert _line(figure)[0] == sorted(_line(figure)[0])


def test_listed_group_names_that_differ_only_by_spaces_are_refused() -> None:
    data = {"a": ["Control", "Control "] * 4, "v": [1.0, 2, 3, 4, 5, 6, 7, 8]}
    levels, plot = ["Control", "Control "], ff.Figure(data)
    for build in (
        lambda: plot.boxplot("v", "a", levels), lambda: plot.violin("v", "a", levels), lambda: plot.sina("v", "a", levels),
        lambda: ff.band(levels), lambda: ff.categorical(levels=levels), lambda: ff.box_stats("v", "a", levels),
    ):
        with pytest.raises(ff.SpecValueError, match="only by spaces"):
            build()


@pytest.mark.parametrize("center,error", [
    *itertools.product(["mean", "geomean"], ["sem", "sd", "ci", "range"]), ("median", "range"), ("median", "iqr")])
@pytest.mark.parametrize("value", [0.1, 1 / 3, 7e-9, 12345.678])
@pytest.mark.parametrize("count", [2, 3, 7, 10])
def test_identical_readings_have_no_error(center: str, error: str, value: float, count: int) -> None:
    table = ff.table({"v": [value] * count, "g": ["a"] * count}, ff.summary("v", "g", center=center, error=error))
    assert [table[name] for name in ("center", "low", "high")] == [[value]] * 3


@pytest.mark.parametrize("theme", ["house", "publication", "presentation", "nejm"])
@pytest.mark.parametrize("orient", ["right", "top", "top-grid"])
def test_a_bar_without_a_fill_has_the_color_of_its_group(theme: str, orient: str) -> None:
    data = {"visit": ["a", "a", "b", "b"], "arm": ["Drug", "Placebo"] * 2, "v": [1.0, 4, 2, 6]}
    doc = ff.Figure(data).add(ff.bar(fill_opacity=0), x="visit", y="v", color="arm").theme(theme).guide(
        legend="color", orient=orient).frame(left=60, right=100, top=60, bottom=60).resolve()
    found = {role: {item.stroke.color for group, item in _walk(doc.root) if group.role == role and isinstance(item, Path)}
             for role in ("mark", "legend")}
    assert len(found["mark"]) == 2 and found["mark"] == found["legend"]
    assert not any(item.fill for group, item in _walk(doc.root) if group.role == "legend" and isinstance(item, Path))


@pytest.mark.parametrize("chart", ["box", "sina", "numbers", "summary", "log", "bands"])
@pytest.mark.parametrize("group", [0, 1, 2])
@pytest.mark.parametrize("rows", [6, 18, 30])
def test_spread_dots_stay_with_their_group(chart: str, group: int, rows: int) -> None:
    visits, numbers = ["Pre", "On", "Post"], [1, 10, 100] if chart == "log" else [1, 2, 3]
    named = chart in ("box", "sina", "bands")
    data = {"at": [visits[k] if named else numbers[k] for k in range(3) for _ in range(30)],
            "v": [0.0 if k == group and i < rows else 2.0 + (i * 7 + k) % 23 for k in range(3) for i in range(30)]}
    data["hit"] = ["" if v else "zero" for v in data["v"]]
    plot = ff.Figure(data).size(2.6, 2.5)
    if chart in ("box", "sina"):
        plot = plot.boxplot("v", "at", visits) if chart == "box" else plot.sina("v", "at", visits)
    else:
        plot = plot.scale(x=ff.band(visits) if named else ff.log(ticks=numbers) if chart == "log" else ff.linear(ticks=numbers))
        plot = plot.add(ff.segment(cap=4), ff.summary("v", "at", error="sd"), x="at", y="low", y2="high") if (
            chart == "summary") else plot.add(ff.point(r=1), x="at", y="v")
    doc = plot.add(ff.point(r=2, spread=True if named else "x"), x="at", y="v", color="hit").scale(
        color=ff.categorical(blank="skip")).guide(legend="none").resolve()
    places = [_ticks(doc, "x")[str(name)] for name in (visits if named else numbers)]
    dots = [item for owner, item in _walk(doc.root) if owner.role == "mark" and isinstance(item, Markers)][-1].positions
    assert len(dots) == rows
    assert {min(range(3), key=lambda k: abs(x - places[k])) for x, _ in dots} == {group}


@pytest.mark.parametrize("ends", [("7", "7.0"), ("0.3", "0.30000000000000004")])
def test_endpoints_at_one_place_leave_nothing_to_see(ends: tuple[str, str]) -> None:
    data = {"x": [1, 2, 1], "g": ["A", "A", "B"], "low": ["1", "2", ends[0]], "high": ["3", "4", ends[1]]}
    drawn = {"x": "x", "y": "low", "y2": "high", "color": "g"}
    with pytest.raises(ResolveError):
        ff.Figure(data).add(ff.area(), **drawn).add(ff.segment(), **drawn).resolve()
    ff.Figure(data).add(ff.area(), **drawn).add(ff.segment(cap=4), **drawn).resolve()


@pytest.mark.parametrize("own", ["summary", "rows", "keyed rows"])
@pytest.mark.parametrize("mark", ["interval", "point"])
@pytest.mark.parametrize("flip", [False, True])
@pytest.mark.parametrize("means", [(-1.0, 1.0), (3.0, 4.0), (-3.0, -2.0)])
def test_uncolored_marks_stay_on_their_bar(means: tuple[float, float], flip: bool, mark: str, own: str) -> None:
    if own == "summary":
        rows = [(visit, arm, mean + step) for visit in ("W4", "W8") for arm, mean in zip(("Control", "Drug"), means) for step in (-3, 0, 3)]
        data, each = dict(zip(("visit", "arm", "v"), zip(*rows))), [ff.summary("v", ["visit", "arm"], error="sd")]
    else:
        data, each = {"visit": ["W4", "W4", "W8", "W8"], "arm": ["Control", "Drug"] * 2, "center": means * 2,
                      "low": [mean - 3 for mean in means * 2], "high": [mean + 3 for mean in means * 2], "id": list("abcd")}, []
    at, along = ("y", "x") if flip else ("x", "y")
    shown = {along: "low", along + "2": "high"} if mark == "interval" else {along: "center"}
    if mark == "point" and means[0] < 0 < means[1]:
        return  # one bar up and one down share a place, and so do their points
    doc = ff.Figure(data).add(ff.bar(), *each, **{at: "visit", along: "center"}, color="arm").add(
        ff.segment() if mark == "interval" else ff.point(), *each, key="id" if own == "keyed rows" else None,
        **{at: "visit"}, **shown).resolve()
    side, bars, marks = 1 if flip else 0, [], []
    for group, item in _walk(doc.root):
        if group.role == "mark" and isinstance(item, Markers):
            marks += [place[side] for place in item.positions]
        elif group.role == "mark" and isinstance(item, Path):
            ends = item.points[side::2]
            (bars if item.verbs[-1] == "Z" else marks).append((min(ends) + max(ends)) / 2)
    assert len(set(bars)) == 4 and sorted(marks) == pytest.approx(sorted(bars))


def test_a_fitted_curve_does_not_crowd_spread_dots() -> None:
    data = {"x": [1, 1, 1, 2, 2, 2, 4, 4, 4], "y": [5, 5, 6, 7, 7, 8, 8, 8, 8]}
    doc = ff.Figure(data).regression("x", "y").add(ff.point(spread="x"), x="x", y="y").resolve()
    assert len({(round(x, 1), round(y, 1)) for x, y in _points(doc).values()}) == 9


def test_a_band_without_a_width_does_not_show_a_group() -> None:
    data = {"visit": [1, 1, 2, 2] * 2, "arm": list("AAAABBBB"), "v": [1, 3, 2, 4, 6, 6, 7, 7]}
    each = ff.summary("v", ["visit", "arm"], error="range")
    band = ff.Figure(data).add(ff.area(), each, x="visit", y="low", y2="high", color="arm")
    for plot in (band, band.add(ff.segment(), each, x="visit", y="low", y2="high", color="arm")):
        with pytest.raises(ResolveError) as caught:
            plot.resolve()
        assert "does not show" in str(caught.value.__cause__)
    band.add(ff.line(), each, x="visit", y="center", color="arm").resolve()


@pytest.mark.parametrize("step", [False, True])
@pytest.mark.parametrize("days", [[2, 7, 10], ["2", "7", "10"], ["2024-02-01", "2024-03-01", "2024-10-01"]])
def test_an_area_without_a_height_does_not_show_a_group(days: list, step: bool) -> None:
    def draw(flat: list[float], low: str | None) -> None:
        data = {"day": days * 2, "arm": ["A"] * 3 + ["B"] * 3, "v": [*flat, 4, 5, 6], "low": [0] * 6}
        channels = {"y": "low", "y2": "v"} if low else {"y": "v"}
        ff.Figure(data).add(ff.area(fill_opacity=0.5, step=step), x="day", color="arm", **channels).resolve()

    for low in (None, "low"):
        draw([2, 0, 0], low)
        for flat in ([0, 0, 0], *([[0, 0, 3]] if step else [])):
            with pytest.raises(ResolveError) as caught:
                draw(flat, low)
            assert "does not show" in str(caught.value.__cause__)


def test_line_names_that_differ_only_by_spaces_are_refused() -> None:
    data = {"visit": [1, 2, 3, 4], "v": [2, 10, 3, 4], "patient": ["P1", "P1 ", "P1", "P1"]}
    with pytest.raises(ResolveError) as caught:
        ff.Figure(data).add(ff.point(), x="visit", y="v").add(ff.line(), x="visit", y="v", detail="patient").resolve()
    assert "only by spaces" in str(caught.value.__cause__)


@pytest.mark.parametrize("chart", ["boxplot", "violin", "sina"])
def test_a_mean_and_its_interval_go_over_a_distribution(chart: str) -> None:
    data = {"g": ["C"] * 5 + ["D"] * 5, "v": [1, 2, 3, 4, 9, 3, 4, 5, 6, 7]}
    each = ff.summary("v", "g", error="ci")
    plot = getattr(ff.Figure(data), chart)("v", "g", ["C", "D"])
    doc = plot.add(ff.segment(cap=4), each, x="g", y="low", y2="high").add(ff.point(r=5), each, x="g", y="center").resolve()
    means = [item for group, item in _walk(doc.root) if group.role == "mark" and isinstance(item, Markers)][-1]
    ticks = _ticks(doc, "x")
    assert sorted(x for x, _ in means.positions) == pytest.approx([ticks["C"], ticks["D"]])


def test_two_close_visits_do_not_crowd_the_others() -> None:
    hours = [0, 1, 2, 24, 48, 72]
    doc = ff.Figure({"hour": [hour for hour in hours for _ in range(3)], "score": [2] * 18}).add(
        ff.point(spread="x"), x="hour", y="score").resolve()
    places = sorted(x for x, _ in _points(doc).values())
    assert all(b - a > 1 for a, b in pairwise(places[-9:]))


def test_thin_bars_do_not_cover_each_other() -> None:
    plot = ff.Figure({"day": [0, 1, 2, 7, 28, 365], "n": [4, 1, 5, 6, 5, 7]}).scale(x=ff.linear()).size(3, 2.4)
    drawn = plot.add(ff.bar(), x="day", y="n")
    for theme in ("house", "nature"):
        bars = [item for group, item in _walk(drawn.theme(theme).resolve().root) if group.role == "mark" and isinstance(item, Path)]
        middles = sorted((min(bar.points[::2]) + max(bar.points[::2])) / 2 for bar in bars)
        wide = max(bars[0].points[::2]) - min(bars[0].points[::2]) + bars[0].stroke.width
        assert middles[2] - middles[0] > wide
    with pytest.raises(ResolveError) as caught:
        plot.add(ff.bar(size=6), x="day", y="n").resolve()
    assert "the bar at 0 is hidden behind other bars" in str(caught.value.__cause__)


_READINGS = [(visit, arm, f"{arm}{k}", 10.0 + 30 * (visit == "W2") + 5 * (arm == "D") + 2 * k)
             for visit in ("W1", "W2") for arm in ("C", "D") for k in range(3)]


def _side_by_side(base: str, layer: str, rows: str, own: bool, keyed: bool, flip: bool) -> Document | None:
    """A layer over bars or dodged dots, from the same summary, a summary table or the raw readings."""
    cells: dict[tuple[str, str], list[float]] = {}
    for visit, arm, _, value in _READINGS:
        cells.setdefault((visit, arm), []).append(value)
    if rows == "table":
        data = {"visit": [visit for visit, _ in cells], "arm": [arm for _, arm in cells],
                "center": [sum(own) / 3 for own in cells.values()], "low": [min(own) for own in cells.values()],
                "high": [max(own) for own in cells.values()]}
        each = ()
    else:
        data = dict(zip(("visit", "arm", "patient", "value"), map(list, zip(*_READINGS)), strict=True))
        each = (ff.summary("value", ["visit", "arm"], error="range"),)
    data["id"] = [f"row {n}" for n in range(len(data["visit"]))]
    at, up = ("y", "x") if flip else ("x", "y")
    place = {at: "visit", up: "value" if rows == "raw" else "center"}
    plot = ff.Figure(data).size(6, 4.5)
    if base == "bars":
        plot = plot.add(ff.bar(), *each, **{at: "visit", up: "center"}, color="arm")
    else:
        plot = plot.add(ff.point(), *each, **{at: "visit", up: "center"}, color="arm", dodge="arm")
    more = {"color": "arm"} if own else {}
    if rows == "raw":
        each = ()
        if layer == "segment":
            return None
        if layer == "line":
            more["detail"] = "patient"
    elif layer == "line" and not own:
        more["detail"] = "arm"
    if keyed and rows != "summary":
        if layer == "line":
            return None
        more["key"] = "id"
    if layer == "segment":
        place = {at: "visit", up: "low", f"{up}2": "high"}
    marks = {"point": ff.point(r=1.5), "spread": ff.point(r=1, spread=True), "segment": ff.segment(cap=2), "line": ff.line()}
    return plot.add(marks[layer], *each, **place, **more).resolve()


@pytest.mark.parametrize("rows", ["summary", "table", "raw"])
@pytest.mark.parametrize("layer", ["point", "spread", "segment", "line"])
@pytest.mark.parametrize("base", ["bars", "dots"])
def test_every_layer_follows_the_groups_beside_each_other(base: str, layer: str, rows: str) -> None:
    for own, keyed, flip in itertools.product((False, True), repeat=3):
        doc = _side_by_side(base, layer, rows, own, keyed, flip)
        if doc is None:
            continue
        across = 1 if flip else 0
        marks = [item for group, item in _walk(doc.root) if group.role == "mark" and isinstance(item, Path | Markers)]

        def places(mark: Path | Markers) -> list[float]:
            if isinstance(mark, Markers):
                return [spot[across] for spot in mark.positions]
            side = mark.points[across::2]
            return list(side) if layer == "line" and not mark.fill else [(min(side) + max(side)) / 2]

        first = 4 if base == "bars" else 2
        groups = sorted(place for mark in marks[:first] for place in places(mark))
        assert len(groups) == 4
        found = [place for mark in marks[first:] for place in places(mark)]
        assert len(found) == (12 if rows == "raw" else 4)
        near = 20 if layer == "spread" else _NEAR
        for group in groups:
            assert sum(abs(place - group) < near for place in found) == len(found) // 4, (own, keyed, flip)


@pytest.mark.parametrize("theme", ["nature", "nejm"])
def test_a_group_of_zero_keeps_its_name_in_the_legend(theme: str) -> None:
    bars = ff.Figure({"visit": ["W1", "W2"] * 2, "arm": ["A", "A", "B", "B"], "n": [3, 4, 0, 0]})
    turn = 2 * math.pi
    slices = ff.Figure({"name": ["a", "b"], "at": [0.0, 0.0], "start": [0.0, turn], "stop": [turn, turn]})
    axis = ff.linear(domain=(-1, 1), ticks=[])
    for plot in (bars.add(ff.bar(), x="visit", y="n", color="arm"), bars.add(ff.bar(stack=True), x="visit", y="n", color="arm"),
                 slices.add(ff.arc(radius=50), x="at", y="at", theta="start", theta2="stop", color="name", key="name")
                 .scale(x=axis, y=axis)):
        names = [item.text for group, item in _walk(plot.theme(theme).resolve().root)
                 if group.role == "legend" and isinstance(item, GlyphRun)]
        assert {"A", "B"} <= set(names) or {"a", "b"} <= set(names)


def test_a_line_of_one_visit_needs_another_layer_to_show_it() -> None:
    bars = ff.Figure({"visit": ["W1", "W1", "W2"], "arm": ["A", "B", "A"], "n": [3, 4, 5]}).add(
        ff.bar(), x="visit", y="n", color="arm")
    for width in range(250, 650, 13):
        bars.add(ff.line(), x="visit", y="n", color="arm").size(width / 100, 4).resolve()
    patients = ff.Figure({"day": [1, 2, 1], "score": [3, 4, 3], "patient": ["p1", "p1", "p2"]})
    lines = patients.add(ff.line(), x="day", y="score", detail="patient")
    with pytest.raises(ResolveError) as caught:
        lines.resolve()
    assert "at least two x values for 'p2'" in str(caught.value.__cause__)
    lines.add(ff.point(), x="day", y="score").resolve()


def test_a_bar_behind_a_longer_one_must_show_its_end() -> None:
    plot = ff.Figure({"site": ["a", "b"], "target": [5, 6], "actual": [4, 7]}).add(ff.bar(fill="#CBD5E1"), x="site", y="target")
    for front in (ff.bar(size=14), ff.bar(fill_opacity=0.4)):
        plot.add(front, x="site", y="actual").resolve()
    with pytest.raises(ResolveError) as caught:
        plot.add(ff.bar(), x="site", y="actual").resolve()
    assert "the bar at 'b' is hidden behind other bars" in str(caught.value.__cause__)


def test_stacks_hide_and_can_be_hidden() -> None:
    cells = {"tissue": ["Blood", "Blood", "Skin", "Skin"], "part": ["A", "B"] * 2, "n": [300, 280, 100, 50]}
    for target, hidden in ((400, True), (300, True), (700, False)):  # 300 is where the two parts meet
        plot = (ff.Figure({**cells, "target": [target, target, 700, 700]})
                .add(ff.bar(fill="#CBD5E1"), ff.summary("target", "tissue"), x="tissue", y="center")
                .add(ff.bar(stack=True), x="tissue", y="n", color="part"))
        if not hidden:
            plot.resolve()
            continue
        with pytest.raises(ResolveError) as caught:
            plot.resolve()
        assert "the bar at 'Blood' is hidden behind other bars" in str(caught.value.__cause__)
    days = {"day": [0, 0, 1, 1, 60, 60], "part": ["A", "B"] * 3, "n": [1, 2, 5, 6, 3, 4]}
    plot = ff.Figure(days).scale(x=ff.linear())
    plot.add(ff.bar(stack=True, size=3), x="day", y="n", color="part").resolve()
    with pytest.raises(ResolveError) as caught:
        plot.add(ff.bar(stack=True, size=40), x="day", y="n", color="part").resolve()
    assert "the bar at 0 is hidden behind other bars" in str(caught.value.__cause__)


def test_margins_do_not_replace_facets() -> None:
    data = {"id": ["a", "b", "c", "d"], "day": [1, 2, 1, 2], "y": [1, 2, 3, 4], "arm": ["Control", "Control", "Drug", "Drug"]}
    panels = ff.Figure(data).add(ff.line(), key="id", x="day", y="y").facet("arm")
    with pytest.raises(ValueError, match="would replace the panels from facet"):
        panels.frame(left=40, right=10, top=10, bottom=40)


def test_nothing_disappears_behind_later_bars() -> None:
    data = {"arm": ["A", "A", "B", "B"], "v": [2.0, 3, 4, 5], "low": [1.0, 1, 2, 2], "high": [2.0, 2, 3, 3], "part": list("wxyz")}
    mean = ff.summary("v", "arm")
    behind = {"point": lambda plot: plot.add(ff.point(), x="arm", y="low"),
              "segment": lambda plot: plot.add(ff.segment(), x="arm", y="low", y2="high"),
              "text": lambda plot: plot.add(ff.text(content="n = 2", fill="#dc2626"), x=ff.val("A"), y=ff.val(1))}
    fronts = {"bar": (ff.bar(), mean, {"x": "arm", "y": "center"}), "stack": (ff.bar(stack=True), None, {"x": "arm", "y": "v", "color": "part"})}
    for name, add in behind.items():
        for bar, transform, place in fronts.values():
            layer = (bar,) if transform is None else (bar, transform)
            add(ff.Figure(data).add(*layer, **place)).resolve()  # the bars first
            with pytest.raises(ResolveError) as caught:
                add(ff.Figure(data)).add(*layer, **place).resolve()
            assert f"a {name} is hidden behind the bar layer" in str(caught.value.__cause__)
    plot = ff.Figure(data).add(ff.point(), x="arm", y="low").add(ff.segment(cap=4), mean, x="arm", y="low", y2="high")
    plot.add(ff.bar(fill_opacity=0.4), mean, x="arm", y="center").resolve()
    # The lower half of an error bar may be behind its bar.
    ff.Figure(data).add(ff.segment(cap=4), mean, x="arm", y="low", y2="high").add(ff.bar(), mean, x="arm", y="center").resolve()


def test_marks_from_one_row_move_with_its_spread_dot() -> None:
    data = {"id": [f"r{i}" for i in range(12)], "patient": [f"P{i}" for i in range(6)] * 2, "visit": ["Before"] * 6 + ["After"] * 6,
            "y": [5, 5, 5, 6, 6, 5, 7, 7, 7, 7, 8, 8], "low": [4, 4, 4, 5, 5, 4, 6, 6, 6, 6, 7, 7], "high": [6, 6, 6, 7, 7, 6, 8, 8, 8, 8, 9, 9]}
    dots = {"key": "id", "x": "visit", "y": "y"}
    for visits in (data["visit"], [0] * 6 + [14] * 6):
        for dodge in ({}, {"dodge": "arm", "color": "arm"}):
            plot = ff.Figure({**data, "visit": visits, "arm": ["C", "D"] * 6})
            if dodge and visits[0] == 0:
                continue  # groups side by side need categories
            mark = ff.point(spread="x" if visits[0] == 0 else True)
            lines = plot.add(ff.line(), x="visit", y="y", detail="patient").add(mark, **dots, **dodge).resolve()
            places = _points(lines)
            assert len({x for x, _ in places.values()}) > 2
            ends = {(round(x, 6), round(y, 6)) for x, y in _corners(lines)}
            assert ends == {(round(x, 6), round(y, 6)) for x, y in places.values()}
            bars = (plot.add(mark, **dots, **dodge)
                    .add(ff.segment(), key="id", x="visit", y="low", y2="high").resolve())
            assert {round(x, 6) for x, _ in _corners(bars)} == {round(x, 6) for x, _ in _points(bars).values()}
    # The interval of a group, repeated on each of its rows, stays in the middle.
    group = {**data, "low": [4] * 6 + [6] * 6, "high": [6] * 6 + [9] * 6}
    middle = ff.Figure(group).add(ff.point(spread=True), **dots).add(ff.segment(), x="visit", y="low", y2="high").resolve()
    assert sorted({x for x, _ in _corners(middle)}) == pytest.approx(sorted(_ticks(middle, "x").values()))
    # A line through the means is not drawn from the rows of the dots.
    mean = ff.Figure(data).add(ff.point(spread=True), **dots).add(ff.line(), ff.summary("y", "visit"), x="visit", y="center").resolve()
    (first, _), (last, _) = _corners(mean)
    assert [first, last] == pytest.approx(sorted(_ticks(mean, "x").values()))
    # Marks over .sina() go to the dots of their own rows too.
    sina = ff.Figure(data).sina("y", "visit", ["Before", "After"], key="id")
    ringed = sina.add(ff.point(hollow=True, r=4), key="id", x="visit", y="y").resolve()
    dots, rings = (dict(zip(item.keys, item.positions, strict=True)) for owner, item in _walk(ringed.root)
                   if owner.role == "mark" and isinstance(item, Markers))
    assert {key: pytest.approx(spot) for key, spot in dots.items()} == rings
    dots = _points(sina.resolve())
    paired = sina.add(ff.line(), x="visit", y="y", detail="patient").resolve()
    ends = {(round(x, 6), round(y, 6)) for x, y in _corners(paired)}
    assert ends >= {(round(x, 6), round(y, 6)) for x, y in dots.values()}


def test_each_row_has_one_place_in_every_layer() -> None:
    data = {"id": ["c0", "c1", "d0", "d1"], "patient": ["C", "C", "D", "D"], "visit": [0, 12] * 2, "y": [5, 6, 5, 6],
            "arm": ["Control"] * 2 + ["Drug"] * 2, "control": ["Control"] * 2 + [""] * 2, "drug": [""] * 2 + ["Drug"] * 2}
    where, colors = {"key": "id", "x": "visit", "y": "y"}, ff.categorical(levels=["Control", "Drug"], blank="skip")
    plot = ff.Figure(data).scale(x=ff.linear(domain=(0, 12)), color=colors)
    dots = plot.add(ff.point(spread="x"), **where, color="arm")
    for ring in (ff.point(hollow=True, r=5), ff.point(hollow=True, r=5, spread="x")):
        doc = dots.add(ff.line(), x="visit", y="y", detail="patient").add(ring, **where, color="drug").resolve()
        found: dict[str, set[tuple[float, float]]] = {}
        for owner, item in _walk(doc.root):
            if owner.role == "mark" and isinstance(item, Markers):
                assert owner.clip is None  # at the end of the axis, the dots move inward
                for key, (x, y) in zip(item.keys, item.positions, strict=True):
                    found.setdefault(key, set()).add((round(x, 6), round(y, 6)))
        assert all(len(spots) == 1 for spots in found.values()) and len(set.union(*found.values())) == 4
        assert {(round(x, 6), round(y, 6)) for x, y in _corners(doc)} == set.union(*found.values())
        ends = _ticks(doc, "x")
        assert all(ends["0"] <= x <= ends["12"] for x, _ in set.union(*found.values()))
    split = plot.add(ff.point(spread="x"), **where, color="control").add(ff.point(spread="x"), **where, color="drug")
    assert len(set(_points(split.resolve()).values())) == 4  # two layers of dots do not cover each other


@pytest.mark.parametrize("ties", [18, 40, 90])
def test_a_crowded_visit_at_the_end_of_the_axis_keeps_its_dots_apart(ties: int) -> None:
    data = {"week": [0] * (ties + 2) + [12] * (ties + 2), "score": ([0] * ties + [4, 4]) * 2}
    plot = ff.Figure(data).size(2.5, 2.2).add(ff.point(spread="x"), x="week", y="score").scale(x=ff.linear(domain=(0, 12)))
    doc = plot.resolve()
    spots, ends = [(round(x, 3), round(y, 3)) for x, y in _points(doc).values()], _ticks(doc, "x")
    assert len(set(spots)) == len(spots) and all(ends["0"] - 1e-3 <= x <= ends["12"] + 1e-3 for x, _ in spots)


def test_readings_outside_a_set_range_are_not_spread_into_it() -> None:
    data = {"day": [-1] * 5 + [4, 7, 14], "v": [3] * 5 + [4, 5, 6], "low": [2] * 5 + [3, 4, 5], "high": [4] * 5 + [5, 6, 7]}
    plot = ff.Figure(data).size(3.25, 2.5).frame(left=40, right=20, top=20, bottom=40).scale(x=ff.linear(domain=(0, 14)))
    doc = plot.add(ff.point(spread="x"), x="day", y="v").add(ff.segment(), x="day", y="low", y2="high").resolve()
    start = _ticks(doc, "x")["0"]
    assert sum(x >= start - 1e-3 for x, _ in _points(doc).values()) == 3
    assert sum(item.points[0] >= start - 1e-3 for group, item in _walk(doc.root)
               if group.id.startswith("segment") and isinstance(item, Path)) == 3


def test_a_ring_has_room_among_spread_dots() -> None:
    data = {"id": ["a", "b", "c"], "g": ["A"] * 3, "v": [5, 5, 5], "hit": ["", "hit", ""]}
    where = {"key": "id", "x": "g", "y": "v"}
    doc = ff.Figure(data).add(ff.point(r=1, spread=True), **where).add(ff.point(r=4, hollow=True), **where, color="hit").scale(
        color=ff.categorical(levels=["hit"], blank="skip")).resolve()
    dots = _points(doc)
    assert all(abs(dots[name][0] - dots["b"][0]) >= 5.0 for name in "ac")


def test_an_interval_follows_the_dots_of_its_own_value() -> None:
    data = {"g": ["A"] * 3, "before": [2, 2, 3], "after": [7, 8, 9], "upper": [7.2, 8.2, 9.2], "mid": [4, 5, 6], "low": [3, 4, 5]}
    plot = ff.Figure(data).add(ff.point(spread=True), x="g", y="before").add(ff.point(spread=True), x="g", y="after")
    doc = plot.add(ff.segment(), x="g", y="after", y2="upper").resolve()
    dots = [item.positions for group, item in _walk(doc.root) if group.role == "mark" and isinstance(item, Markers)]
    assert [item.points[0] for group, item in _walk(doc.root) if group.id.startswith("segment") and isinstance(item, Path)
            ] == pytest.approx([x for x, _ in dots[1]])
    with pytest.raises(ResolveError) as caught:
        plot.add(ff.segment(), x="g", y="low", y2="upper").resolve()
    assert "could belong to the dots of 'before' or 'after'" in str(caught.value.__cause__)


@pytest.mark.parametrize("scores", [[10, 9, 11, 2, 30, 4], ["10", "9", "11", "2", "30", "4"]])
def test_a_line_in_a_panel_runs_from_left_to_right(scores: list[object]) -> None:
    data = {"id": list("abcdef"), "week": [0, 1, 2] * 2, "score": scores, "arm": ["C"] * 3 + ["D"] * 3}
    root = ff.Figure(data).add(ff.line(), key="id", x="week", y="score").facet("arm").resolve().root
    lines = [item for group, item in _walk(root) if group.role == "mark" and isinstance(item, Path)]
    assert len(lines) == 2 and all(list(line.points[::2]) == sorted(line.points[::2]) for line in lines)


def test_an_ordered_line_needs_an_order_whatever_else_is_set() -> None:
    axes = {name: ff.linear(domain=(0, 8), ticks=[0, 8], tick_labels=["0", "8"]) for name in ("x", "y")}
    plot = ff.Figure({"t": [1, 2, 2, 3], "v": [5, 7, 2, 4]}).add(ff.line(), x="t", y="v", order="t").scale(**axes)
    for figure in (plot, plot.frame(left=40, right=20, top=20, bottom=40)):
        with pytest.raises(ResolveError) as caught:
            figure.resolve()
        assert "line rows share one x position" in str(caught.value.__cause__)


def test_a_frame_never_cuts_the_bars_of_a_histogram() -> None:
    counts = ff.Figure({"v": [1] * 6 + [2] * 9 + [3] * 2}).hist("v", width=1).frame(left=40, right=20, top=20, bottom=40)
    counts.scale(y=ff.linear(domain=(0, 12))).resolve()
    with pytest.raises(ResolveError) as caught:
        counts.scale(y=ff.linear(domain=(0, 5))).resolve()
    assert "outside the declared y range" in str(caught.value.__cause__)
    with pytest.raises(ResolveError) as caught:
        counts.scale(x=ff.linear(domain=(1, 2.5))).resolve()
    assert "outside the declared x range" in str(caught.value.__cause__)


def test_the_height_of_an_area_is_never_cut() -> None:
    data = {"week": [1, 1, 2, 2, 3, 3], "v": [2, 4, 13, 15, 3, 5]}
    means = ff.Figure(data).frame(left=40, right=20, top=20, bottom=40).add(ff.area(), ff.summary("v", "week"), x="week", y="center")
    for plot in (means, means.add(ff.point(), x="week", y="v")):
        plot.scale(x=ff.linear(domain=(1, 2))).resolve()
        for limits in ((0, 10), (1, 20)):
            with pytest.raises(ResolveError) as caught:
                plot.scale(y=ff.linear(domain=limits)).resolve()
            assert "outside the declared y range" in str(caught.value.__cause__)


def test_a_point_layer_does_not_let_a_bar_be_cut() -> None:
    plot = ff.Figure({"x": [0, 1, 2], "y": [2, 3, 4]}).add(ff.bar(), x="x", y="y").add(ff.point(), x="x", y="y")
    for framed in (plot, plot.frame(left=40, right=20, top=20, bottom=40)):
        for limits, reason in (((-0.5, 1.5), "outside the declared x range"), ((0, 2), "reaches past the end of the x axis")):
            with pytest.raises(ResolveError) as caught:
                framed.scale(x=ff.linear(domain=limits)).resolve()
            assert reason in str(caught.value.__cause__)
        framed.scale(x=ff.linear(domain=(-0.5, 2.5))).resolve()


def test_a_bar_covered_by_an_equal_one_is_refused() -> None:
    data = {"site": ["a", "b"], "target": [5, 8], "actual": [5, 6], "zero": [0, 6], "full": [100, 100], "share": [100, 40]}
    plot = ff.Figure(data).add(ff.bar(fill="#CBD5E1"), x="site", y="target")
    with pytest.raises(ResolveError) as caught:
        plot.add(ff.bar(), x="site", y="actual").resolve()
    assert "the bar at 'a' is hidden behind other bars" in str(caught.value.__cause__)
    ff.Figure(data).add(ff.bar(), x="site", y="zero").add(ff.bar(size=8), x="site", y="actual").resolve()
    # The whole behind each share is one length, so the reader still sees it at the other site.
    ff.Figure(data).add(ff.bar(fill="#CBD5E1"), x="site", y="full").add(ff.bar(), x="site", y="share").resolve()
    with pytest.raises(ResolveError):
        ff.Figure({**data, "share": [100, 100]}).add(ff.bar(), x="site", y="full").add(ff.bar(), x="site", y="share").resolve()


def test_the_median_line_never_hides_the_small_dots_of_a_sina() -> None:
    data = {"g": ["A"] * 41, "v": [5.0] * 41}
    for r in (1.0, 1.4, 2.1, 3.0):
        root = ff.Figure(data).sina("v", "g", ["A"], r=r).resolve().root
        widths = [item.stroke.width for owner, item in _walk(root) if owner.id.startswith("segment/median")]
        assert widths and max(widths) < 2 * r


def test_means_can_be_set_apart_like_readings() -> None:
    data = {"patient": [f"P{i}" for i in range(8) for _ in range(3)], "arm": ["A", "B"] * 12, "v": list(range(24))}
    means = ff.Figure(data).add(ff.point(), ff.summary("v", ["patient", "arm"], error="none"), ff.sina("center", "arm", ["A", "B"]),
                                x="place", y="value")
    assert len(_points(means.resolve())) == 16


def test_white_marks_need_ink_under_them_inside_a_diagonals_bounds() -> None:
    plot = ff.Figure({"x": [0, 10], "y": [0, 10], "a": [3, 7], "b": [7, 3]}).guide(grid="none")
    diagonal = plot.add(ff.line(width=24, ink="#111111"), x="x", y="y")
    word = ff.text(content="OK", fill="#ffffff", size=10)
    rings = ff.point(hollow=True, r=6, stroke_color="#ffffff", stroke_width=1)
    with pytest.raises(ResolveError, match="would not show"):
        diagonal.add(word, x=ff.val(3), y=ff.val(7)).resolve()
    with pytest.raises(ResolveError, match="would not show"):
        diagonal.add(rings, x="a", y="b").resolve()
    diagonal.add(word, x=ff.val(5), y=ff.val(5)).resolve()
    diagonal.add(rings, x="a", y="a").resolve()


@pytest.mark.parametrize("theme", ["house", "publication", "nature", "nejm"])
@pytest.mark.parametrize("shape", ["bars", "bars of groups", "dark bars", "see-through bars", "histogram", "band"])
def test_a_mark_shows_on_a_shape_of_its_own_color(shape: str, theme: str) -> None:
    plot = ff.Figure({"g": ["A", "B"], "x": [1.0, 3.0], "base": [0.0, 0.0], "low": [0.2, 0.3], "mid": [0.5, 0.6],
                      "high": [0.8, 0.9], "top": [1.0, 1.0]}).size(3, 3).theme(theme)
    x = "g" if "bars" in shape else "x"
    bare = (plot.hist("x", width=2, start=0) if shape == "histogram"
            else plot.add(ff.area(fill_opacity=1), x=x, y="base", y2="top") if shape == "band"
            else plot.add(ff.bar(**{"dark bars": {"fill": "#334155"}, "see-through bars": {"fill": "#1e3a8a", "fill_opacity": 0.8}}.get(shape, {})),
                          x=x, y="top", **({"color": "g"} if shape == "bars of groups" else {})))
    fill = next(item.fill for group, item in _walk(bare.resolve().root) if isinstance(item, Path) and group.role == "mark")
    own = "#{:02x}{:02x}{:02x}".format(*(round(channel * 255) for channel in (fill.r, fill.g, fill.b)))
    before = _pixels(bare)
    opacity = 0.8 if shape == "see-through bars" else 1.0
    seen = min(set(before), key=lambda pixel: math.dist(
        pixel, [255 * (channel * opacity + 1.0 - opacity) for channel in (fill.r, fill.g, fill.b)]))
    for name, layer in {
        "dots": (ff.point(), {"y": "mid"}), "own dots": (ff.point(fill=own), {"y": "mid"}),
        "rings": (ff.point(hollow=True), {"y": "mid"}), "own rings": (ff.point(hollow=True, stroke_color=own), {"y": "mid"}),
        "intervals": (ff.segment(), {"y": "low", "y2": "high"}), "own intervals": (ff.segment(ink=own), {"y": "low", "y2": "high"}),
        "line": (ff.line(), {"y": "mid"}), "own line": (ff.line(ink=own), {"y": "mid"}),
        "rule": (ff.rule(), {"x": None, "y": ff.val(0.5)}), "own rule": (ff.rule(color=own), {"x": None, "y": ff.val(0.5)}),
        "text": (ff.text(content="here"), {"x": ff.val("A" if x == "g" else 1), "y": ff.val(0.5)}),
        "own text": (ff.text(content="here", fill=own), {"x": ff.val("A" if x == "g" else 1), "y": ff.val(0.5)}),
    }.items():
        mark, place = layer
        try:
            after = _pixels(bare.add(mark, **{side: field for side, field in {"x": x, **place}.items() if field}))
        except ResolveError as error:
            assert ("rings" in name or "text" in name) and "about the same color" in str(error.__cause__), name
            continue
        shown = sum(old == seen and max(map(abs, map(int.__sub__, old, new))) > 60
                    for old, new in zip(before, after, strict=True))
        assert shown >= 12, name


def _pixels(plot: ff.FigureBuilder) -> list[tuple[int, int, int]]:
    drawn = Image.open(io.BytesIO(plot.to_png(dpi=144))).convert("RGBA")
    data = Image.alpha_composite(Image.new("RGBA", drawn.size, "white"), drawn).convert("RGB").tobytes()
    return list(zip(data[::3], data[1::3], data[2::3], strict=True))


def test_marks_over_a_stack_are_where_its_parts_are() -> None:
    data = {"site": ["Lung", "Lung", "Liver", "Liver"], "cell": ["T", "B", "T", "B"], "n": [5.0, 3.0, 8.0, 2.0],
            "low": [4.4, 2.4, 7.4, 1.4], "high": [5.6, 3.6, 8.6, 2.6], "added low": [4.4, 7.4, 7.4, 9.4],
            "added high": [5.6, 8.6, 8.6, 10.6], "added": [5.0, 8.0, 8.0, 10.0], "middle": [2.5, 6.5, 4.0, 9.0],
            "total": [8.0, 8.0, 10.0, 10.0], "viability": [3.0, 3.0, 2.0, 2.0]}
    stack = ff.Figure(data).add(ff.bar(stack=True), x="site", y="n", color="cell")
    side_by_side = ff.Figure(data).add(ff.bar(), x="site", y="n", color="cell")
    for mark, place in ((ff.point(), {"y": "n"}), (ff.point(), {"y": "n", "color": "cell"}),
                        (ff.line(), {"y": "n", "color": "cell"}), (ff.segment(), {"y": "low", "y2": "high"})):
        side_by_side.add(mark, x="site", **place).resolve()
        with pytest.raises(ResolveError) as caught:
            stack.add(mark, x="site", **place).resolve()
        assert "stacked bars stand on each other" in str(caught.value.__cause__)
    for mark, place in ((ff.point(), {"y": "added"}), (ff.point(), {"y": "middle"}), (ff.point(), {"y": "total"}),
                        (ff.point(), {"y": "viability"}), (ff.segment(), {"y": "added low", "y2": "added high"})):
        stack.add(mark, x="site", **place).resolve()


    # In the wrong part of the bar, and at one place because the parts are equal.
    for changed in ({"at": [6.5, 1.5, 9.0, 1.0]}, {"n": [4.0] * 4, "at": [4.0] * 4}):
        plot = ff.Figure(data | changed).add(ff.bar(stack=True), x="site", y="n", color="cell")
        assert "stack" in _refusal(plot.add(ff.point(), x="site", y="at", color="cell"))
    # One value for each bar, close to the counts, on an axis of percentages.
    close = {"n": [2.4, 1.7, 5.3, 5.0], "at": [2.3, 2.3, 4.9, 4.9]}
    ff.Figure(data | close).add(ff.bar(stack="percent"), x="site", y="n", color="cell").add(
        ff.point(), x="site", y="at").resolve()


def _refusal(plot: ff.FigureBuilder) -> str:
    with pytest.raises(ResolveError) as caught:
        plot.resolve()
    return str(caught.value.__cause__)


def test_an_ordered_line_follows_the_places_on_an_axis_of_names() -> None:
    visits = ff.Figure({"visit": ["1", "2", "10", "3"] * 2, "v": [1.0, 2.0, 4.0, 3.0, 1.5, 2.5, 4.5, 3.5]})
    means = ff.summary("v", "visit", error="none")
    for plot in (visits, visits.boxplot("v", "visit", ["1", "2", "3", "10"])):
        for order in ({}, {"order": "visit"}):
            drawn = plot.add(ff.line(), means, x="visit", y="center", **order).resolve()
            line = [item for group, item in _walk(drawn.root) if group.role == "mark" and isinstance(item, Path)][-1]
            assert len(line.points) == 8 and list(line.points[::2]) == sorted(line.points[::2])


def test_dots_of_groups_on_a_number_axis_keep_their_readings() -> None:
    pain = [6, 6, 6, 7, 7, 8, 4, 4, 5, 5, 5, 6, 2, 3, 3, 3, 3, 4]
    plot = ff.Figure({"week": [0] * 6 + [4] * 6 + [8] * 6, "pain": pain}).add(ff.point(spread=True), x="pain", y="week")
    assert 'spread="y"' in _refusal(plot)
    drawn = plot.scale(y=ff.band([0, 4, 8])).resolve()
    assert len({round(x, 3) for x, _ in _points(drawn).values()}) == len(set(pain))


@pytest.mark.parametrize("weeks, readings", [
    ([0] * 3 + [4] * 3 + [8] * 2, [2, 2, 4, 2, 2, 4, 2, 4]),
    ([0] * 3 + [1] * 3 + [52] * 2, [2, 3, 4, 2, 3, 4, 2, 4]),
])
def test_numeric_spread_keeps_the_reading_on_its_tick(weeks: list[int], readings: list[int], tmp_path: pathlib.Path) -> None:
    base = ff.Figure({"week": weeks, "reading": readings})
    for axis, value in (("x", "y"), ("y", "x")):
        mapping = {axis: "week", value: "reading"}
        old = base.add(ff.point(spread=True), **mapping).save(tmp_path / axis)
        error = _refusal(ff.FigureBuilder.load(old))
        assert 'spread="x"' in error and 'spread="y"' in error
        plot = base.add(ff.point(spread=axis), **mapping).scale(**{value: ff.linear(ticks=[2, 3, 4])})
        doc = ff.FigureBuilder.load(plot.save(tmp_path / f"explicit-{axis}")).resolve()
        ticks = _ticks(doc, value)
        points = _points(doc)
        assert len(set(points.values())) == len(weeks)
        for i, reading in enumerate(readings):
            assert points[str(i)]["xy".index(value)] == pytest.approx(ticks[str(reading)])


def test_vertical_spread_moves_linked_marks_and_keeps_irregular_visits() -> None:
    data = {"week": [0, 0, 1, 1, 52, 52], "v": [2, 2, 5, 5, 3, 3], "patient": ["A", "B"] * 3,
            "low": [1, 1, 4, 4, 2, 2], "high": [3, 3, 6, 6, 4, 4]}
    where = {"x": "v", "y": "week"}
    plot = ff.Figure(data).add(ff.point(spread="y"), **where).scale(y=ff.linear(domain=[0, 52], ticks=[0, 26, 52]))
    doc = (plot.add(ff.line(), detail="patient", order="week", **where)
           .add(ff.point(hollow=True, r=4), **where).add(ff.segment(), x="low", x2="high", y="week").resolve())
    dots, rings = [item.positions for owner, item in _walk(doc.root) if owner.role == "mark" and isinstance(item, Markers)]
    assert dots == rings and len(set(dots)) == 6
    assert _corners(doc, "A") == list(dots[::2])
    assert _corners(doc, "B") == list(dots[1::2])
    assert [y for _, y in _corners(doc, "segment")[::2]] == pytest.approx([y for _, y in dots])
    ticks = _ticks(doc, "y")
    assert ticks["0"] - dots[2][1] == pytest.approx((ticks["0"] - ticks["52"]) / 52)
    assert all(ticks["52"] <= y <= ticks["0"] for _, y in dots)
    assert min(y for _, y in dots[:2]) > max(y for _, y in dots[2:4])


def test_spread_directions_cannot_disagree_for_one_group() -> None:
    plot = ff.Figure({"week": [0, 0, 4], "v": [2, 2, 4]})
    where = {"x": "week", "y": "v"}
    dots = plot.add(ff.point(spread="y"), **where)
    assert "same axis" in _refusal(dots.add(ff.point(spread="x"), **where))
    assert "groups are on x" in _refusal(dots.scale(x=ff.band([0, 4])))


def test_spread_on_dates_requires_a_direction_and_preserves_the_readings() -> None:
    dates = ["2026-01-01", "2026-01-29", "2026-02-26"]
    plot = ff.Figure({"visit": dates * 2, "v": [2, 4, 2] * 2})
    for axis, value in (("x", "y"), ("y", "x")):
        mapping = {axis: "visit", value: "v"}
        assert "spread=True" in _refusal(plot.add(ff.point(spread=True), **mapping))
        dots = _points(plot.add(ff.point(spread=axis), **mapping).resolve())
        assert len(set(dots.values())) == 6
        assert len({point["xy".index(value)] for point in dots.values()}) == 2


def test_vertical_spread_keeps_the_groups_already_separated_on_x() -> None:
    data = {"site": ["North"] * 3, "stage": ["Early"] * 3, "arm": ["A", "A", "B"]}
    plot = ff.Figure(data)
    mapping = {"x": "site", "y": "stage", "dodge": "arm"}
    original = _points(plot.add(ff.point(), **mapping).resolve())
    spread = _points(plot.add(ff.point(spread="y"), **mapping).resolve())
    assert len(set(spread.values())) == 3
    assert spread["2"] == original["2"]
    assert all(spread[key][0] == original[key][0] for key in original)


def test_a_line_of_means_by_depth_goes_down_the_depths() -> None:
    data = {"depth": [d for d in (10, 20, 30, 40) for _ in range(3)], "temp": [8, 9, 10, 5, 6, 7, 9, 10, 11, 5, 6, 8]}
    drawn = ff.Figure(data).add(ff.line(), ff.summary("temp", "depth"), x="center", y="depth").resolve()
    line = [y for _, y in _corners(drawn)]
    assert len(line) == 4 and line in (sorted(line), sorted(line, reverse=True))


def test_repeated_places_are_refused_however_much_is_set_by_hand() -> None:
    data = {"day": [0, 1, 2] * 2, "score": [1, 3, 5, 2, 4, 6]}
    axis = {top: ff.linear(domain=[0, top], ticks=[0, top], tick_labels=["0", str(top)]) for top in (2, 8)}
    for mark in (ff.line(), ff.area()):
        plot = ff.Figure(data).add(mark, x="day", y="score").frame(40, 20, 20, 40).scale(x=axis[2], y=axis[8])
        assert "share one x position" in _refusal(plot)


def test_a_group_behind_another_group_is_refused() -> None:
    data = {"t": [0, 1, 2, 3] * 2, "od": [0, 2, 3, 4, 0, 4, 6, 8], "strain": ["Alpha"] * 4 + ["Beta"] * 4,
            "end": [1, 2, 3, 4] * 2, "zero": [0] * 8, "n": [1, 2, 3, 4, 2, 4, 6, 8]}
    for channels, mark in (({"y": "od"}, ff.area), ({"x2": "end", "y": "zero", "y2": "n"}, ff.rect_xy)):
        plot = ff.Figure(data)
        assert "hidden behind" in _refusal(plot.add(mark(), x="t", color="strain", **channels))
        plot.add(mark(fill_opacity=0.4), x="t", color="strain", **channels).resolve()
    line = ff.Figure({"t": [0, 1, 2], "low": [1, 2, 3], "high": [5, 5, 5]}).add(ff.line(), x="t", y="low")
    assert "hidden behind" in _refusal(line.add(ff.area(), x="t", y="high"))


def test_a_facet_keeps_the_places_of_its_categories() -> None:
    data = {"id": list("abcdef"), "dose": [0, 10, 100] * 2, "v": [1, 2, 3, 2, 3, 4], "arm": ["A"] * 3 + ["B"] * 3}
    frame = pd.DataFrame(data).assign(dose=pd.Categorical(data["dose"], [0, 10, 100], ordered=True))
    across = ff.Figure(frame).add(ff.point(), key="id", x="dose", y="v").facet("arm", cols=2)
    assert "put them on y" in _refusal(across)
    drawn = ff.Figure(frame).add(ff.point(), key="id", x="v", y="dose").facet("arm", cols=2).resolve()
    rows = sorted({round(y, 3) for _, y in _points(drawn).values()})
    assert len(rows) == 3 and abs(rows[2] - 2 * rows[1] + rows[0]) < 0.01


def test_a_faceted_forest_plot_can_list_its_layers_in_any_order() -> None:
    data = {"id": list("abcd"), "row": ["Age", "Sex"] * 2, "arm": ["A", "A", "B", "B"], "est": [1.2, 0.8, 1.0, 0.9],
            "low": [0.9, 0.5, 0.7, 0.6], "high": [1.5, 1.1, 1.3, 1.2], "at": [2.0] * 4, "n": [12, 14, 15, 11]}
    layers = ((ff.text(), {"x": "at", "text": "n"}), (ff.segment(), {"x": "low", "x2": "high"}), (ff.point(), {"x": "est"}))
    places = []
    for order in itertools.permutations(layers):
        plot = ff.Figure(data)
        for mark, channels in order:
            plot = plot.add(mark, key="id", y="row", **channels)
        places.append(_points(plot.facet("arm", cols=2).resolve()))
    assert len(places[0]) == 4 and all(place == places[0] for place in places)


def test_a_band_past_a_set_axis_is_refused() -> None:
    plot = ff.Figure({"t": [0, 1, 2], "low": [1, 2, 3], "high": [4, 5, 12]}).add(ff.area(), x="t", y="low", y2="high")
    assert "outside the declared y range" in _refusal(plot.scale(y=ff.linear(domain=[0, 10])).frame(40, 20, 20, 40))


def test_violins_and_sina_dots_have_the_shape_of_their_log_axis() -> None:
    draws = random.Random(3)
    logs = [round(draws.gauss(2.0 if i % 4 else 3.2, 0.25), 3) for i in range(120)]
    data = {"g": ["A"] * 120, "log": logs, "v": [10**value for value in logs]}
    axes = {"log": ff.linear(domain=(1, 4)), "v": ff.log(domain=(10, 10_000), ticks=[10, 100, 1000, 10_000])}
    for shape in (lambda plot, field: plot.sina(field, "g", ["A"]), lambda plot, field: plot.violin(field, "g", ["A"])):
        drawn = [shape(ff.Figure(data).size(3, 3).frame(40, 10, 10, 40), field).scale(y=axis).guide(axis="y", title="v")
                 for field, axis in axes.items()]
        places = [sorted(_points(plot.resolve()).values()) or _corners(plot.resolve(), "violin", "area") for plot in drawn]
        assert places[0] and len(places[0]) == len(places[1])
        assert all(math.dist(a, b) < 0.05 for a, b in zip(*places, strict=True))
