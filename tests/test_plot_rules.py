"""Any mix of layers that fits is drawn; anything else is refused with a reason."""

from __future__ import annotations

import math
import re
import sys
from collections.abc import Callable

import pytest

import finalfigure as ff
from _marks_cases import _markers, _paths
from finalfigure.geom import RGB, Markers, _glyph_runs, _placed_items
from finalfigure.resolve import ResolveError
from finalfigure.stats import loess

XY = {"x": [1.0, 2.0, 3.0], "y": [2.0, 4.0, 3.0], "low": [1.0, 3.0, 2.0], "high": [3.0, 5.0, 4.0],
      "c": ["Low", "Mid", "High"], "g": ["A", "B", "A"], "z": [0.0, 0.5, 1.0],
      "day": ["2024-01-01", "2024-02-01", "2024-03-01"], "year": ["2019", "2020", "2021"]}
LOG = ff.log(domain=[1, 100], ticks=[1, 10, 100], tick_labels=["1", "10", "100"], minor_ticks=[2, 5])
HEAT = {"domain": [0, 1], "range": ["#bfdbfe", "#1d4ed8"], "ticks": [0, 1], "tick_labels": ["low", "high"]}

PATHS = {"x": [1, 2, 1, 2], "y": [1, 2, 2, 3], "path": ["p", "p", "q", "q"], "c": ["A", "B", "B", "A"]}
BOX = {"x": "low", "x2": "high", "y": "low", "y2": "high"}
MEANS = ff.Figure(XY).add(ff.bar(), ff.aggregate("g", ["y"], ["mean"]), x="mean_y", y="g")


def test_value_columns_respect_row_keys_and_the_declared_range() -> None:
    plot = (ff.Figure(XY).add(ff.point(), key="c", x="x", y="y")
            .frame(left=45, right=65, top=24, bottom=34))
    with pytest.raises(ResolveError, match="no column 'missing'"):
        plot.add(ff.text(), key="missing", y="y", text="g").resolve()
    with pytest.raises(ResolveError, match="outside the declared y range"):
        plot.scale(y=ff.linear(domain=[2.1, 5])).add(ff.text(), y="y", text="g").resolve()


def _plot(mark: object = None, data: dict[str, list[object]] | None = None, **channels: object) -> ff.FigureBuilder:
    return ff.Figure(XY | (data or {})).add(mark or ff.point(), **{
        name: field for name, field in ({"x": "x", "y": "y"} | channels).items() if field is not None})


def _axis(*ticks: float, **settings: object) -> ff.LinearScale:
    return ff.linear(domain=[ticks[0], ticks[-1]], ticks=ticks, tick_labels=[f"{t:g}" for t in ticks], **settings)


@pytest.mark.parametrize("plot", [
    _plot(ff.area()).add(ff.point(), x="x", y="y").add(ff.line(), x="x", y="y"),
    _plot(y="low").add(ff.line(), x="x", y="high").add(
        ff.text(content="Last visit, twelve months later", dx=6, align="left"), x=ff.val(3), y=ff.val(4)),
    _plot(ff.bar(), x="c").add(ff.segment(), x="c", y="low", y2="high").add(ff.point(), x="c", y="y"),
    ff.Figure(XY).add(ff.rule(), x=ff.val(0)).add(ff.segment(), x="low", x2="high", y="c").add(ff.point(), x="x", y="c"),
    _plot(ff.segment(), x="low", x2="high").add(ff.line(), x="x", y="y").add(ff.point(), x="x", y="y"),
    _plot(ff.segment(width=20), x="x", y="low", y2="high").add(ff.line(width=20), x="x", y="y"),
    _plot(ff.bar(baseline=1), x="y", y="c").scale(x=LOG),
    _plot(ff.bar(), x="x").scale(x=ff.linear()),
    _plot().scale(y=ff.linear(domain=[0, 5], ticks=[0, 5], tick_labels=["none\nat all", "five\nof them"])),
    _plot(ff.arc(radius=20, stroke_width=3), theta="z", theta2="y"),
    _plot(x=ff.field("c")),
    _plot(x="year"),
    _plot(ff.segment(), x="year", y="low", y2="high").add(ff.point(), x="year", y="y"),
    ff.Figure(XY).add(ff.point(), key="c", x="x", y="y", color="g").annotate(ff.direct_labels(text="c")),
    _plot(ff.line(), x="day").add(ff.rule(), y=ff.val(3)).scale(
        x=ff.temporal(domain=["2024-01-01", "2024-03-01"], ticks=["2024-01-01"], tick_labels=["Jan"])),
    _plot(ff.point(r=30, shape="M 0 0 L 1 0 L 0 1 Z", hollow=True), color="z").scale(color=ff.sequential(**HEAT)),
    ff.Figure(XY).hist("y", width=1.0, start=0.0).add(ff.rule(), x=ff.val(3)),
    _plot(ff.bar(), x="c", data={"c": ["W" * 80, "M" * 80, "High"]}).guide(axis="none"),
    _plot(ff.area(), x="low", x2="high").scale(x=ff.linear(), y=ff.linear()),
    _plot(ff.line(), color="c").add(ff.point(), x="x", y="y", color="c"),
    # Rounding this axis sharpens the line's corners, which rounds the axis again, and so on.
    ff.Figure({"x": [14, 9, 17, 20, 12, 6], "y": [-3, 4, 4, 7, -9, 9]}).add(ff.line(width=12), x="x", y="y"),
    _plot(data={"x": ["a", "b", "c"]}).add(ff.sig_bracket(hook=3.0), x=ff.val("a"), x2=ff.val("b"), y=ff.val(0.0)),
    _plot(data={"x": [-45433.0, -30000.0, -24710.0]}).size(3.5, 2.5),
    _plot(data={"x": [1000000.45, 1000000.05, 1000000.22]}, color="g"),
    ff.Figure(XY).add(ff.area(), key="shape", x="x", y="y"),
], ids=["area-point-line", "wider-second-layer-and-end-label", "bar-interval", "rule-behind",
        "interval-across", "thick", "log-bar", "number-bar", "two-line-ticks", "arc", "groups",
        "numbers-as-text", "years-as-groups", "point-labels", "dates-rule", "heat-shape", "histogram-rule",
        "hidden-long-labels", "area-across", "one-point-lines", "sharp-corner", "bracket-hooks", "end-label",
        "close-large-numbers", "named-area"])
def test_layers_combine_without_a_declared_frame(plot: ff.FigureBuilder) -> None:
    ff.check(plot.resolve(), overlaps=True, trimmed=True)


def test_only_a_box_plot_places_text_by_its_tick_label() -> None:
    renamed = ff.linear(domain=[0, 10], ticks=[0, 10], tick_labels=["0", "1"])
    text, numbers = (_plot(data={"x": values}).scale(x=renamed).resolve() for values in (["1", "5", "7"], [1, 5, 7]))
    assert _markers(text.root)[0].positions == _markers(numbers.root)[0].positions
    data = {"g": ["5", "5", "5", "1", "1", "1"], "v": [1, 2, 3, 2, 3, 4]}
    boxes = ff.Figure(data).boxplot("v", "g", ["5", "1"]).add(ff.point(), x="g", y="v").resolve()
    dots = [x for x, _ in _markers(boxes.root)[-1].positions]
    assert dots[0] < dots[-1]


@pytest.mark.parametrize("groups", [[1, 1, 1, 0, 0, 0], [1.0, 1.0, 1.0, 0.0, 0.0, 0.0]])
@pytest.mark.parametrize("kind", ["boxplot", "sina", "violin"])
def test_a_layer_over_numbered_groups_goes_to_the_group_it_names(kind: str, groups: list[float]) -> None:
    data = {"g": groups, "v": [1, 2, 3, 21, 22, 23]}
    base = getattr(ff.Figure(data), kind)("v", "g", [groups[0], groups[-1]])
    raw = _markers(base.add(ff.point(), x="g", y="v").resolve().root)[-1].positions
    centers = _markers(base.add(ff.point(), ff.summary("v", "g"), x="g", y="center").resolve().root)[-1].positions
    for spots in (raw, centers):
        low, high = max(spots, key=lambda spot: spot[1]), min(spots, key=lambda spot: spot[1])
        assert low[0] < high[0]


@pytest.mark.parametrize("kind", ["boxplot", "violin", "sina"])
def test_new_names_on_the_axis_cannot_move_points_to_another_group(kind: str) -> None:
    names = ff.linear(domain=[-0.5, 1.5], ticks=[0, 1], tick_labels=["Treated", "Placebo"])
    plot = getattr(ff.Figure({"g": [1, 1, 0, 0], "v": [21, 22, 1, 2]}), kind)("v", "g", [1, 0])
    plot.scale(x=names).resolve()
    with pytest.raises(ResolveError, match="group '1' at 0, but this x scale does not name it"):
        plot.add(ff.point(), x="g", y="v").scale(x=names).resolve()


def test_a_bracket_over_named_groups_needs_their_names() -> None:
    plot = ff.Figure({"g": [2.0, 2.0, 0.0, 0.0, 1.0, 1.0], "v": [1, 2, 3, 4, 5, 6]}).boxplot("v", "g", [2.0, 0.0, 1.0])
    with pytest.raises(ResolveError, match="no group '2'"):
        plot.add(ff.sig_bracket(hook=0.2), x=ff.val("2"), x2=ff.val("0"), y=ff.val(7)).resolve()


def test_a_number_that_names_another_group_is_not_a_place() -> None:
    plot = ff.Figure({"g": [1, 1, 2, 2, 3, 3], "v": [1, 2, 3, 4, 5, 6]}).boxplot("v", "g", [1, 2, 3])
    bracket = plot.add(ff.sig_bracket(hook=0.2), x=ff.val("1"), x2=ff.val("2"), y=ff.val(7))
    bracket.resolve()
    with pytest.raises(ResolveError, match="write its name as text"):
        plot.add(ff.sig_bracket(hook=0.2), x=ff.val(1), x2=ff.val(2), y=ff.val(7)).resolve()
    first, second = (_paths(plot.add(ff.rule(), x=ff.val(name)).resolve().root)[-1].points[0] for name in ("1", "2"))
    ends = [path.points for path in _paths(bracket.resolve().root)][-3]
    assert (first, second) == (ends[0], ends[2])


def test_two_layers_cannot_put_different_groups_at_one_place() -> None:
    plot = ff.Figure({"g": ["A", "A", "B", "B"], "v": [1, 2, 21, 22]}).boxplot("v", "g", ["A", "B"])
    with pytest.raises(ResolveError, match="different groups of 'g' at one place"):
        plot.add(ff.point(), ff.sina("v", "g", ["B", "A"]), x="place", y="value").resolve()


def test_a_step_line_keeps_its_values_on_a_reversed_axis() -> None:
    plot = ff.Figure({"day": [0, 1, 3], "v": [100, 75, 50]}).scale(x=ff.linear(domain=[3, 0]))
    drawn = [_paths(plot.add(ff.line(step=True), x="day", y="v", **order).resolve().root)[-1].points
             for order in ({}, {"order": "day"})]
    corners = [sorted(zip(points[::2], points[1::2], strict=True)) for points in drawn]
    assert corners[0] == corners[1]


def test_a_bar_of_no_length_counts_as_a_bar() -> None:
    def bars(values: list[float], **color: str) -> ff.FigureBuilder:
        return ff.Figure({"g": ["A", "A", "B", "B"], "c": ["u", "w"] * 2, "v": values}).add(ff.bar(), x="g", y="v", **color)

    with pytest.raises(ResolveError, match="bar rows share one x position"):
        bars([8, 0, 1, -1]).resolve()

    def places(values: list[float]) -> int:
        return len({round(min(path.points[::2]), 3) for path in _paths(bars(values, color="c").resolve().root) if path.fill})

    assert places([8, 0, 5, 0]) == places([8, 1, 5, 1])
    assert places([8, 0, 5, -2]) == places([8, -1, 5, -2])


def test_a_fit_on_two_log_axes_is_drawn() -> None:
    data = {"x": [1, 2, 3, 4, 5, 6], "y": [23, 25, 26, 31, 33, 33]}
    for x in (ff.log(), ff.linear()):
        ff.Figure(data).regression("x", "y").scale(x=x, y=ff.log()).resolve()


def test_bars_read_numbers_stored_as_text() -> None:
    data = {"g": ["a", "a", "b", "b"], "c": ["u", "w", "u", "w"], "v": [2.0, 3.0, 7.0, 1.0]}
    text = {**data, "v": [str(value) for value in data["v"]]}
    drawn = [ff.Figure(d).add(ff.bar(), x="g", y="v", color="c").to_svg() for d in (data, text)]
    assert drawn[0] == drawn[1]


def test_a_violin_does_not_leave_out_a_group() -> None:
    plot = ff.Figure({"g": [*"AABBCC"], "y": [1, 2, 3, 4, 5, 6]}).violin("y", "g", ["A", "B"])
    with pytest.raises(ResolveError, match="has the group 'C'"):
        plot.resolve()


def test_numbers_stored_as_text_stay_numbers_under_error_bars() -> None:
    data = {"t": ["0", "2", "10"], "v": [2, 3, 4], "low": [1, 2, 3], "high": [3, 4, 5]}
    plot = ff.Figure(data).add(ff.point(), x="t", y="v").add(ff.segment(), x="t", y="low", y2="high")
    first, second, third = (x for x, _ in _markers(plot.resolve().root)[0].positions)
    assert third - second == pytest.approx(4 * (second - first))


def test_a_categorical_column_is_drawn_as_categories() -> None:
    ids = ff.InlineData(columns={"x": ("01", "1", "02"), "y": (1, 1, 1)}, dtypes={"x": "str", "y": "i64"},
                        levels={"x": ("01", "1", "02")})
    spots = [x for x, _ in _markers(ff.Figure(ids).add(ff.point(), x="x", y="y").resolve().root)[0].positions]
    assert len(set(spots)) == 3


@pytest.mark.parametrize(("plot", "message"), [
    (_plot(data={"x": [1.0, math.nan, 3.0]}), "contains missing values"),
    (_plot(data={"x": ["1", "2", "N/A"]}), "mixes numbers with text such as 'N/A'"),
    (_plot(x="day", data={"day": ["2024-01-01", "2024-02-01", "2024-03-01T06:00+02:00"]}).scale(x=ff.temporal()),
     "has a time zone"),
    (_plot(x="day", data={"day": ["2024-01-01T00:00Z", "2024-02-01T00:00Z", "2024-03-01T00:00Z"]}), "has a time zone"),
    (_plot(ff.bar(), x="c", dodge="g", data={"g": ["a", "", "b"]}), "has a blank value"),
    (_plot(ff.bar(stack=True), x="c", color="g", dodge="g"), "remove dodge or stack"),
    (_plot(ff.bar(), x="c").scale(y=ff.log()), "a log axis has no zero for the bar to start from"),
    (_plot(data={"y": [0.0, 1.0, 2.0]}).scale(y=ff.log()), "a log scale needs numbers above zero, got 0.0"),
    (_plot(x="c").scale(x=_axis(0, 5)), "needs numbers"),
    (_plot(x="c").scale(x=ff.band(["Low", "Mid"])), "not one of the band scale levels"),
    (_plot().scale(x=_axis(2, 3)), "x value 1.0 (x) is outside the declared x range"),
    (_plot(data={"x": [0.0, 1.0, 2.0]}).scale(x=LOG), "above zero"),
    (_plot(data={"x": [1e308, -1e308, 0.0]}), "cannot represent values at this magnitude"),
    (_plot(ff.line(), data={"x": [1.0, 1.0, 2.0]}), "line rows share one x position"),
    (_plot(ff.line(), color="c"), "needs at least two x values"),
    (_plot(ff.line(ink="blue")), "must be #rrggbb"),
    (_plot(ff.bar(), x="g"), "draw one bar per category"),
    (_plot(ff.bar(), x="c").scale(x=ff.categorical("c")), "the x axis cannot use ff.categorical"),
    (_plot(x="c", data={"c": ["Low", "", "High"]}), "has a blank category"),
    (_plot(x="c", data={"c": ["Low", "Mid\x01", "High"]}), "has a character that cannot be drawn"),
    (_plot().scale(x=ff.log(domain=[0, 10], ticks=[1], tick_labels=["1"])), "a log scale needs numbers above zero"),
    (_plot().scale(x=ff.linear(ticks=[99])), "x ticks must be inside"),
    (_plot().scale(x=ff.linear().nice(0)), "nice_count must be positive"),
    (_plot(color="g").guide(legend="color", orient="top-grid"), "need a frame"),
    (_plot(color="c", data={"c": ["A" * 30, "B", "C"]}).size(260, 120, "pt").guide(
        legend="color", orient="right"), "the plot would be only"),
    (ff.Figure(XY).add(ff.text(content="a"), x=ff.val(1), y=ff.val(1)), "nothing sets the x axis range"),
    (ff.Figure(ff.InlineData(columns={"x": (1.0, math.nan), "y": (1.0, 2.0)}, dtypes={"x": "f64", "y": "f64"})).add(
        ff.point(), x="x", y="y"), "finite numbers"),
    (_plot(ff.bar(size=400), x="c"), "does not fit the"),
    (_plot(ff.bar(size=30, corner_radius=-1), x="c"), "corner radius must not be negative"),
    (_plot(ff.point(r=60)).scale(x=_axis(1, 3), y=_axis(2, 4)), "over the text"),
    (_plot(ff.bar(), x="y", y="c").scale(x=LOG), "a log scale needs numbers above zero"),
    (_plot(ff.point(shape="M 0 0 L 1 0 Z")), "has no drawable area"),
    (_plot(ff.point(shape="M 0 0 C 1 1 2 2 3 3 Z")), "invalid symbol path"),
    (ff.Figure(PATHS).add(ff.line(), x="x", y="y", color="c", detail="path"), "give each line a name of its own, such as "),
    (ff.Figure(PATHS | {"path": ["p", "p", "", ""]}).add(ff.line(), x="x", y="y", detail="path"), "must be non-empty"),
    (_plot(ff.line(), detail=ff.val("p")), "names a data column"),
    (_plot(ff.line(), detail="missing"), "no column 'missing'"),
    (_plot(ff.line(), order="g"), "numeric"),
    (_plot(detail="g"), "does not use 'detail'"),
    (_plot(ff.line(), key="c", detail="g").facet("g"), "unsupported facet channels"),
    (_plot(ff.arc(radius=20), theta="y", theta2="z"), "arc span must be >= 0"),
    (_plot(ff.rect_xy(), **BOX | {"y2": None}), "missing ['y2']"),
    (_plot(ff.rect_xy(), **BOX, size="x"), "does not use 'size'"),
    (_plot(ff.rect_xy(fill="blue"), **BOX), "must be #rrggbb"),
    (_plot(ff.rect_xy(corner_radius=-1), **BOX), "corner radius must not be negative"),
    (_plot(ff.segment(), **BOX), "segment needs one second endpoint"),
    (_plot(ff.segment(), y2=None), "segment needs one second endpoint"),
    (_plot(y=None), "missing ['y']"),
    (_plot(ff.segment(), x=None, y="low", y2="high"), "missing ['x']"),
    (_plot(ff.area(), x2="high", y2="high"), "ONE ribbon endpoint axis"),
    (_plot(ff.area(baseline=1), y="low", y2="high"), "baseline must remain 0.0"),
    (_plot(ff.area(), y="low", y2="high").scale(y=_axis(0, 4)), "y value 5.0 (high) is outside the declared y range"),
    (_plot().add(ff.rule(), y=ff.val(math.nan)), "constant must be finite"),
    (_plot().add(ff.rule(), y=ff.val(sys.float_info.max)), "cannot represent values at this magnitude"),
    (_plot().add(ff.rule(), y=ff.val("high")), "but no data sets the y categories"),
    (_plot().add(ff.rule(), y=ff.val(1), color="g"), "exactly one channel"),
    (_plot(ff.point(opacity=2.0)), "opacity must be between 0 and 1"),
    (_plot(ff.point(r=-1.0)), "must not be negative"),
    (_plot(ff.point(fill="red")), "must be #rrggbb"),
    (_plot(ff.line(dash=[0.0, 0.0])), "dash needs at least one length above zero"),
    (_plot(color="z").add(ff.line(), x="x", y="y").add(ff.point(), x="x", y="y").scale(color=ff.sequential(**HEAT)),
     "exactly one point layer"),
    (_plot(color="c").scale(color=ff.sequential(**HEAT)), "the color scale needs numbers"),
    (_plot(color="z").scale(color=ff.sequential(**HEAT | {"domain": [1, 1]})), "two different ends"),
    (_plot(color="z").scale(color=ff.sequential(**HEAT | {"range": ["#eff6ff", "blue"]})), "expected a color like"),
    (_plot(color="z", data={"z": [0, math.nan, 1]}).scale(color=ff.sequential(**HEAT)), "missing values"),
    (_plot(color="g").scale(color=ff.categorical("g", levels=["", "A", "B"])), "must not include the empty-string"),
    (_plot(color="g").scale(color=ff.categorical("g", levels=["A"])), "absent from color scale levels: ['B']"),
    (_plot(color="g").theme("monochrome"), "ff.categorical(range="),
    (_plot(x="c").guide(axis="x", label_angle=45), "from -90 to 0 degrees"),
    (_plot().guide(axis="y", label_angle=-15), "category labels on the x axis only"),
    (_plot().guide(grid="x", grid_dash=(-1, 2)), "grid dash values must be finite and not negative"),
    (_plot(x="c", data={"c": [f"{name} category label" * 4 for name in "ABC"]}), "would run into"),
    (_plot(color="c", data={"c": ["A" * 90, "B", "C"]}), "enlarge the figure"),
    (_plot().size(50, 50, "pt"), "too small for a plot"),
    (_plot(ff.line(), x="day").scale(x=ff.temporal(
        domain=["2024-01-01", "2024-03-01"], ticks=["2023-01-01"], tick_labels=["Jan"])), "outside the x domain"),
    (_plot(x="day", data={"day": ["2024-01-01", "soon", "2024-03-01"]}).scale(x=ff.temporal(
        domain=["2024-01-01", "2024-03-01"], ticks=["2024-01-01"], tick_labels=["Jan"])), "expected a date like"),
    (ff.Figure({"v": [1.0, 2.0, 3.0], "g": ["a", "a", "b"]}).boxplot("v", "g", ["a", "b"]).scale(
        x=ff.band(["a", "b"])), "remove the band x scale"),
    (ff.Figure(XY), "at least one layer"),
    (_plot(key="g"), "duplicate stable key 'A'"),
    (_plot(ff.rect_xy(), x="z", x2="x", y2="high").add(ff.rule(), ff.bin("x", width=1), y=ff.val(1)), "transforms"),
    (MEANS.scale(x=_axis(0, 2), y=ff.band(["A", "B"])), "is outside the declared x range"),
    (MEANS.scale(x=_axis(0, 5), y=ff.band(["A"])), "'B' is not one of the band scale levels"),
    (_plot(color="c", data={"c": [f"An extremely long organization label {name}" for name in "ABC"]}).size(
        200, 240, "pt").scale(x=ff.linear().nice(5), y=ff.linear().nice(5), color=ff.categorical("c")).page_overflow(
        "clip"), "layout leaves a -"),
    (_plot().scale(x=ff.linear(domain=[1, 1])), "the x domain needs two different ends"),
    (_plot(ff.line(), color="c", order="x"), "needs at least two x values for 'High'"),
    (_plot(ff.line(), color="c").add(ff.rule(), y=ff.val(3)), "needs at least two x values for 'High'"),
    (_plot(ff.line(), color="c").add(ff.point(), x="x", y="low"), "needs at least two x values for 'High'"),
    (_plot(ff.line(), color="c").add(ff.segment(), x="x", y="low", y2="high"), "needs at least two x values for 'High'"),
    (_plot(ff.point(r=50.0), x="c").guide(axis="none").size(200, 200, "pt"), "outside the panel (left by "),
    (_plot(y="c").add(ff.sig_bracket(hook=1.0), x=ff.val(1), x2=ff.val(2), y=ff.val("Low")), "at a number on the y axis"),
    (ff.Figure(XY).add(ff.rule(), y=ff.val(1)).add(ff.sig_bracket(hook=1.0), x=ff.val("a"), x2=ff.val("b"), y=ff.val(1)),
     "declare the x scale with ff.band"),
    (_plot().scale(x=ff.sequential(**HEAT)), "the x axis cannot use ff.sequential"),
    (_plot(ff.segment(), y="y", y2="y", data={"x": ["1", "2", "N/A"]}).add(ff.line(), x="x", y="y"), "mixes numbers with text"),
    (_plot(ff.segment(), x="d", y="y", y2="x", data={"d": ["2024-01-01", "2024-01-02 ", "2024-10-01"]}),
     "column 'd' mixes dates with text"),
    (_plot(ff.segment(), y="y", y2="e", data={"e": ["3", "6", "N/A"]}), "column 'e' mixes numbers with text such as 'N/A'"),
    (_plot(x="d", data={"d": ["2024-01-01", "2024-01-02", "2024-2-01"]}), "column 'd' mixes dates with text such as '2024-2-01'"),
])
def test_a_plot_that_cannot_be_drawn_says_why(plot: ff.FigureBuilder, message: str) -> None:
    with pytest.raises(ResolveError) as error:
        plot.resolve()
    assert message in str(error.value.__cause__)


@pytest.mark.parametrize(("make", "message"), [
    (lambda: ff.categorical(levels=["a", "a", "b"]), "must not repeat 'a'"),
    (lambda: ff.band(["a", "b", "a"]), "must not repeat 'a'"),
    (lambda: ff.band([]), "at least 1 item"),
    (lambda: ff.linear(domain=[0, 5], ticks=[0, 1, 1]), "must not repeat 1"),
    (lambda: ff.linear(ticks=[1, 2], tick_labels=["one"]), "expected 2 items to match 'ticks'; got 1"),
    (lambda: ff.log(domain=[1, math.inf], ticks=[1], tick_labels=["1"]), "expected a finite number"),
    (lambda: ff.sequential(**HEAT | {"domain": [0]}), "expected exactly 2 items"),
    (lambda: ff.sequential(**HEAT | {"range": ["#eff6ff"]}), "expected at least 2 items"),
    (lambda: ff.sequential(**HEAT | {"tick_labels": ["low"]}), "expected 2 items to match 'ticks'"),
    (lambda: ff.Figure(XY).boxplot("y", "g", []), "at least 1 item"),
    (lambda: ff.Figure({"x": {5, 6}}), "is a set"),
    (lambda: ff.Figure({"x": {0: 5, 1: 6}}), "pass the DataFrame itself"),
    (lambda: ff.density("y", grid=[0, 1, 1e8]), "from 2 to 10000"),
    (lambda: ff.regress("x", "y", output="band", grid_count=10**8), "must be <= 10000"),
    (lambda: ff.Figure(XY).violin("y", "g", []), "at least one name"),
    (lambda: ff.Figure(XY).violin("y", "g", ["A", "B"]).boxplot("y", "g", ["B", "A"]), "same levels in the same order"),
    (lambda: ff.Figure(XY).hist("x", width=1).facet("g").resolve(), "facets do not support histograms"),
    (lambda: _plot().page_overflow("ignore"), "page_overflow"),
    (lambda: _plot().theme("missing").resolve(), "unknown theme 'missing'; registered themes: default"),
    (lambda: _plot(color="g", data={"g": ["A", "B\x00", "A"]}).to_svg(), "not permitted in XML"),
])
def test_a_setting_is_refused_where_it_is_written(make: Callable[[], object], message: str) -> None:
    with pytest.raises(ValueError, match=re.escape(message)):
        make()


@pytest.mark.parametrize(("plot", "axes"), [
    (ff.Figure(XY).add(ff.point(), ff.bin("y", width=1, start=2), x="count", y="bin_start"), "0 0.5 1 1.5 2 count 2 2.5 3 3.5 4 y"),
    (_plot(ff.line(width=5), data={"x": [1.0, 3.0, 2.0], "y": [1.0, 3.0, 2.0], "same": [1, 1, 1]}, order="same"),
     "1 1.5 2 2.5 3 x 1 1.5 2 2.5 3 y"),
    (_plot(data={"x": [1.0, 2.0, 3000.0], "one": ["A", "A", ""], "two": ["A", "A", ""]}, color="one").add(
        ff.point(), x="x", y="y", color="two").scale(color=ff.categorical(blank="skip")), "1.8 2 x"),
    (ff.Figure({"g": ["A"] * 4, "v": [1000, 1001, 1002, 1003]}).violin("v", "g", ["A"]), "996 998 1000"),
    (_plot().scale(x=_axis(1, 2)).frame(50, 20, 20, 50), "1 2 x"),
    (_plot(data={"x": [0.02, 1, 300], "y": [2e6, 40, 900]}).scale(x=ff.log(), y=ff.log()),
     "0.1 1 10 100 x 10² 10³ 10⁴ 10⁵ 10⁶ y"),
    (_plot(data={"y": [0.4, 0.7, 1.4]}).scale(y=ff.log()), "0.4 0.6 0.8 1 1.2 1.4 y"),
    (_plot(x="day"), "Jan Feb Mar day"),
    (_plot(x="day", data={"day": ["2023-12-30", "2024-01-02", "2024-01-05"]}), "Dec 30 Dec 31 Jan 1 Jan 2 Jan 3 Jan 4 Jan 5 day"),
    (_plot(x="day", data={"day": ["2024-03-01", "2025-01-01", "2025-06-01"]}), "Apr 2024 Jul 2024 Oct 2024 Jan 2025 Apr 2025 day"),
    (_plot(x="day", data={"day": ["2024-03-01T08:00", "2024-03-01 20:00", "2024-03-02T10:00"]}), "12:00 18:00 Mar 2 06:00 day"),
    (ff.Figure(XY).add(ff.area(), ff.density("y"), x="x", y="density").scale(x=_axis(0, 4)).frame(50, 20, 20, 50), "0 4 y"),
], ids=["swapped-bins", "tied-order", "undrawn-row", "violin-far-from-zero", "crop-on-one-axis",
        "log", "log-under-ten-times", "months", "days", "two-years", "hours", "crop-density-tails"])
def test_axes_describe_what_is_drawn(plot: ff.FigureBuilder, axes: str) -> None:
    assert axes in " ".join(run.text for run in _glyph_runs(plot.resolve().root))


def test_a_hollow_point_has_an_outline_in_its_own_color() -> None:
    doc = _plot(ff.point(hollow=True, stroke_width=1), color="g").scale(color=ff.categorical(range=["#ff0000", "#00ff00"])).resolve()
    assert [symbol.path.stroke.color for symbol in doc.symbols] == [RGB(1.0, 0.0, 0.0), RGB(0.0, 1.0, 0.0)]


def test_a_category_label_may_sit_beside_the_axis_title() -> None:
    _plot(ff.bar(), x="y", y="c").guide(axis="y", title="Severity group").resolve()
    _plot(ff.bar(), x="y", y="g", data={"g": ["Placebo", "High dose", "Low"]}).resolve()


def test_two_fits_share_a_figure() -> None:
    doc = ff.Figure(XY).regression("x", "y").regression("x", "z").resolve()
    assert [item.id for _, item in doc.root.items].count("series") == 4


def test_a_stroke_color_alone_draws_an_outline() -> None:
    symbol, = _plot(ff.point(stroke_color="#ff0000")).resolve().symbols
    assert symbol.path.stroke.color == RGB(1.0, 0.0, 0.0) and symbol.path.stroke.width > 0


def test_a_layer_keeps_its_own_key_beside_an_unkeyed_bar() -> None:
    data = {"x": ["A", "B"], "y": [3, 5], "id": ["0", "1"], "name": ["aa", "bb"]}
    doc = (ff.Figure(data).add(ff.bar(fill="#93c5fd"), x="x", y="y").add(ff.point(), key="id", x="x", y="y")
           .annotate(ff.direct_labels(text="name", from_layer=1))).resolve()
    assert [run.key for run in _glyph_runs(doc.root) if run.text in data["name"]] == ["0", "1"]


def test_labels_of_unkeyed_points_do_not_follow_row_order() -> None:
    rows = [{"x": 1, "y": 1, "name": "Alpha"}, {"x": 1.01, "y": 1, "name": "Beta"}, {"x": 2, "y": 2, "name": "Z"}]

    def places(rows: list[dict]) -> set[tuple]:
        doc = ff.Figure(rows).add(ff.point(), x="x", y="y").annotate(ff.direct_labels(text="name")).resolve()
        return {(run.text, run.drag_dx, run.drag_dy) for run in _glyph_runs(doc.root) if run.key}

    assert places(rows) == places(rows[::-1])


def test_a_point_beyond_the_range_changes_no_other_point() -> None:
    data = {"x": [0, 1, 3], "y": [1, 1, 1], "name": ["a", "b", "far"]}
    doc = (ff.Figure(data).add(ff.point(r=10), key="name", x="x", y="y").scale(x=_axis(0, 1), y=_axis(0, 2))
           .frame(50, 40, 40, 50).annotate(ff.direct_labels(text="name"))).resolve()
    clips = {key: bool(clips) for item, _, _, clips in _placed_items(doc.root) if isinstance(item, Markers)
             for key in item.keys}
    assert clips == {"a": False, "b": False, "far": True}
    assert "far" not in [run.text for run in _glyph_runs(doc.root)]


def test_framed_bars_cannot_hide_each_other() -> None:
    plot = ff.Figure({"g": ["A", "A"], "v": [1, 1]}).add(ff.bar(), x="g", y="v")
    with pytest.raises(ResolveError, match="bar rows share one x position"):
        plot.scale(x=ff.band(["A"]), y=_axis(0, 2)).frame(50, 40, 40, 50).resolve()


def test_loess_averages_all_rows_at_one_x() -> None:
    assert loess([0, 0, 0, 1, 1, 1], [1, 1, 7, 4, 4, 10], span=0.3) == [(0, 3.0), (1, 6.0)]


def test_groups_of_numbers_are_ordered_by_size() -> None:
    data = {"x": [1, 2, 3], "y": [1, 2, 3], "dose": [100, 5, 10], "id": ["a", "b", "c"]}
    for plot in (ff.Figure(data).add(ff.point(), x="x", y="y", color="dose"),
                 ff.Figure(data).add(ff.point(), key="id", x="x", y="y").facet("dose")):
        assert [run.text for run in _glyph_runs(plot.resolve().root) if run.text in ("5", "10", "100")] == ["5", "10", "100"]


def test_a_legend_lists_the_groups_its_guide_names() -> None:
    plot = _plot(color="c")
    names = [run.text for run in _glyph_runs(plot.guide(legend="color", values=["Mid"]).resolve().root)]
    assert "Mid" in names and "Low" not in names
    with pytest.raises(ResolveError, match="not groups"):
        plot.guide(legend="color", values=["Medium"]).resolve()
