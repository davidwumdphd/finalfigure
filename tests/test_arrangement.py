"""Bars side by side or stacked, dots spread apart, and error bars from raw readings."""

import itertools
import math

import pytest

import finalfigure as ff
from _marks_cases import _bounds, _walk
from finalfigure.geom import Markers, Path
from finalfigure.resolve.cartesian._arrange import spread
from finalfigure.resolve.pipeline import ResolveError
from finalfigure.stats import summarize

PARTS = {"site": ["A", "A", "A", "B", "B", "B"], "cell": ["x", "y", "z"] * 2, "n": [30.0, 20.0, 10.0, 5.0, 10.0, 5.0]}


def _marks(figure: ff.FigureBuilder) -> dict[str, object]:
    return {group.id: item for group, item in _walk(figure.resolve().root)
            if group.role == "mark" and isinstance(item, (Path, Markers))}


def test_groups_stand_side_by_side_in_legend_order() -> None:
    bars = _marks(ff.Figure(PARTS).add(ff.bar(), x="site", y="n", color="cell").scale(
        color=ff.categorical(levels=["z", "y", "x"])))
    boxes = [_bounds(bars[f"A/{cell}"]) for cell in "zyx"]
    assert all(left[2] < right[0] for left, right in itertools.pairwise(boxes))
    assert boxes[-1][2] < _bounds(bars["B/z"])[0]


@pytest.mark.parametrize("stack,totals", [(True, (60.0, 20.0)), ("percent", (100.0, 100.0))])
def test_stacked_bars_meet_and_add_up(stack: object, totals: tuple[float, float]) -> None:
    bars = _marks(ff.Figure(PARTS).add(ff.bar(stack=stack), x="site", y="n", color="cell").scale(
        y=ff.linear(domain=[0, 100], ticks=[0, 100])).frame(40, 100, 20, 40).size(300, 160, "pt"))
    for site, total in zip("AB", totals):
        boxes = [_bounds(bars[f"{site}/{cell}"]) for cell in "xyz"]
        assert all(math.isclose(above[3], below[1]) for above, below in itertools.pairwise(boxes))
        assert math.isclose(boxes[-1][3] - boxes[0][1], total)  # one point is one unit


@pytest.mark.parametrize("change,problem", [
    ({"cell": ["x", "x", "z"] * 2}, "two bars share 'A' and 'x'"),
    ({"n": [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]}, "add up to zero"),
    ({"n": [-1.0, 2.0, 3.0, 1.0, 1.0, 1.0]}, "zero or more"),
])
def test_stacks_that_would_mislead_are_refused(change: dict, problem: str) -> None:
    with pytest.raises(ResolveError, match=problem):
        ff.Figure(PARTS | change).add(ff.bar(stack="percent"), x="site", y="n", color="cell").resolve()


def test_spread_dots_do_not_touch_whatever_the_row_order() -> None:
    values = [((i * 37) % 29) / 2.0 for i in range(60)]
    names = [("", f"{i:02d}") for i in range(60)]
    moved = spread([0.0] * 60, values, names, [2.0] * 60)
    for (x1, y1), (x2, y2) in itertools.combinations(zip(moved, values), 2):
        assert math.hypot(x1 - x2, y1 - y2) >= 4.0 - 1e-6
    order = sorted(range(60), key=lambda i: (i * 17) % 60)
    again = spread([0.0] * 60, [values[i] for i in order], [names[i] for i in order], [2.0] * 60)
    assert again == [moved[i] for i in order]


def test_equal_dots_keep_their_place_when_unkeyed_rows_move() -> None:
    def places(colors: str) -> dict[str, list[float]]:
        drawn = _marks(ff.Figure({"g": ["a"] * 4, "v": [1.0] * 4, "c": list(colors)}).add(
            ff.point(spread=True), x="g", y="v", color="c"))
        return {name: sorted(x for x, _ in drawn[name].positions) for name in "AB"}

    assert places("ABAB") == places("BBAA")


def test_dots_colored_by_a_number_spread_too() -> None:
    drawn = _marks(ff.Figure({"g": ["a"] * 3, "v": [1.0] * 3, "z": [1.0, 2.0, 3.0]}).add(
        ff.point(spread=True), x="g", y="v", color="z").scale(
        color=ff.sequential(domain=[0, 5], range=["#000000", "#ff0000"], ticks=[0, 5], tick_labels=["0", "5"])))
    assert len({x for dots in drawn.values() for x, _ in dots.positions}) == 3


def test_a_stack_ignores_a_data_column_named_like_its_own() -> None:
    plain = ff.Figure(PARTS).add(ff.bar(stack=True), x="site", y="n", color="cell")
    named = ff.Figure(PARTS | {"stack end": [80.0] * 6}).add(ff.bar(stack=True), x="site", y="n", color="cell")
    assert plain.resolve() == named.resolve()


def test_crowded_dots_stay_in_their_category() -> None:
    figure = ff.Figure({"g": ["b", *["a"] * 200], "v": [2.0, *[1.0] * 200]}).add(
        ff.point(spread=True), x="g", y="v").size(200, 160, "pt")
    xs = [x for x, _ in _marks(figure)["series"].positions]
    assert max(xs[1:]) - min(xs[1:]) < 80.0


# 4, 6, 8, 10: mean 7, SD sqrt(20/3), t(0.975, 3) = 3.182446305
SD = math.sqrt(20.0 / 3.0)


@pytest.mark.parametrize("options,center,low,high", [
    ({"error": "sd"}, 7.0, 7.0 - SD, 7.0 + SD),
    ({"error": "sem"}, 7.0, 7.0 - SD / 2, 7.0 + SD / 2),
    ({"error": "ci"}, 7.0, 7.0 - 3.182446305 * SD / 2, 7.0 + 3.182446305 * SD / 2),
    ({"error": "range"}, 7.0, 4.0, 10.0),
    ({"error": "iqr", "center": "median"}, 7.0, 5.5, 8.5),
    ({"error": "none", "center": "geomean"}, 1920.0 ** 0.25, 1920.0 ** 0.25, 1920.0 ** 0.25),
])
def test_summary_matches_hand_worked_values(options: dict, center: float, low: float, high: float) -> None:
    settings = {"center": "mean", "ci": 0.95} | options
    found = summarize([10.0, 4.0, 8.0, 6.0], settings["center"], settings["error"], settings["ci"])
    assert found == pytest.approx((center, low, high), rel=1e-8)


def test_summary_refuses_an_error_bar_for_one_reading() -> None:
    data = {"g": ["a", "a", "b"], "v": [1.0, 2.0, 3.0]}
    with pytest.raises(ResolveError, match="'b' has one value"):
        ff.Figure(data).add(ff.point(), ff.summary("v", "g"), x="g", y="center").resolve()
