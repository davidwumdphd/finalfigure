"""Ordinary first figures that used to crash, lose their styling or draw wrong."""

from __future__ import annotations

from pathlib import Path

import pytest
from _marks_cases import assert_rejected

import finalfigure as ff
from finalfigure.fonts import inter_faces
from finalfigure.geom import GlyphRun, Group
from finalfigure.resolve.pipeline import ResolveError
from finalfigure.text import measure_pt

_AXIS = ff.linear(domain=[0, 8], ticks=[0, 4, 8], tick_labels=["0", "4", "8"])
_MARGINS = {"left": 45, "right": 60, "top": 15, "bottom": 40}


def _runs(group: Group, x: float = 0.0) -> list[tuple[float, GlyphRun]]:
    """Every piece of text with the x position where it starts."""
    found: list[tuple[float, GlyphRun]] = []
    for pos, item in group.items:
        start = x + pos.x
        if isinstance(item, Group):
            found += _runs(item, start + item.transform.e)
        elif isinstance(item, GlyphRun):
            found.append((start, item))
    return found


def _texts(plot: ff.FigureBuilder) -> list[str]:
    return [run.text for _, run in _runs(plot.resolve().root)]


def _points(**style: object) -> ff.FigureBuilder:
    return (
        ff.Figure({"dose": [1.0, 7.0], "response": [2.0, 6.0], "level": [0.0, 1.0]})
        .size(3, 2.5, unit="in")
        .add(ff.point(**style), x="dose", y="response", color="level")
        .scale(x=_AXIS, y=_AXIS, color=ff.sequential(
            domain=[0, 1], range=["#bfdbfe", "#0000ff"], ticks=[0, 1], tick_labels=["0", "1"]))
        .frame(**_MARGINS)
    )


def test_bars_with_error_bars_take_the_default_width() -> None:
    data = {"arm": ["A", "B"], "mean": [3.0, 5.0], "low": [2.0, 4.0], "high": [4.0, 6.0]}

    def bars(size: float = 0.0) -> str:
        return (
            ff.Figure(data).size(3, 2.5, unit="in")
            .add(ff.bar(size=size), x="arm", y="mean")
            .add(ff.segment(), x="arm", y="low", y2="high")
            .scale(x=ff.band(["A", "B"]), y=_AXIS).frame(**_MARGINS).to_svg()
        )

    band = (3 * 72 - 45 - 60) / 2
    assert bars() == bars(size=0.8 * band)


@pytest.mark.parametrize("margins", [
    {**_MARGINS, "top": 150, "bottom": 120}, {**_MARGINS, "left": 200},
])
def test_margins_that_leave_no_room_are_rejected(margins: dict[str, float]) -> None:
    assert_rejected(_points().frame(**margins), "leaves no room for the plot")


@pytest.mark.parametrize("width", [2.2, 2.6, 3.25])
def test_automatic_tick_labels_do_not_run_together(width: float) -> None:
    plot = (
        ff.Figure({"age": [36, 45, 52, 80], "crp": [1, 3, 2, 9], "arm": ["Low dose", "Placebo"] * 2})
        .size(width, 2.2, unit="in").add(ff.point(), x="age", y="crp", color="arm")
    )
    labels = sorted(
        ((int(run.text), x, run) for x, run in _runs(plot.resolve().root)
         if run.text.isdigit() and int(run.text) > 10),
        key=lambda label: label[0],
    )
    assert len(labels) >= 2
    assert labels[0][0] >= 30 and labels[-1][0] <= 90
    for (_, x, run), (_, next_x, _) in zip(labels, labels[1:]):
        assert next_x - x >= measure_pt(inter_faces().regular, run.text, run.size) + 0.25 * run.size


def test_automatic_ticks_leave_room_for_larger_labels() -> None:
    plot = (
        ff.Figure({"age": [36, 45, 52, 80], "crp": [1, 3, 2, 9]}).size(2.6, 1.3, unit="in")
        .add(ff.point(), x="age", y="crp").guide(axis="y", label_size=16)
    )
    ff.check(plot.resolve(), overlaps=True)


def test_a_chosen_tick_count_is_kept() -> None:
    data = {"age": [36, 80], "crp": [1, 9]}
    plot = ff.Figure(data).size(1.6, 2.2, unit="in").add(ff.point(), x="age", y="crp")
    chosen = plot.scale(x=ff.linear().nice(5))
    assert {"40", "50", "60", "70", "80"} <= set(_texts(chosen))


@pytest.mark.parametrize("style", [
    {"hollow": True}, {"stroke_color": "#ff0000", "stroke_width": 2}, {"shape": "M -1 -1 L 1 -1 L 0 1 Z"},
])
def test_marker_styles_apply_with_a_continuous_color(style: dict[str, object]) -> None:
    assert _points(**style).to_svg() != _points().to_svg()


def test_hollow_points_need_their_outline_for_a_continuous_color() -> None:
    assert_rejected(_points(hollow=True, stroke_color="#ff0000"), "remove stroke_color")


def test_axis_titles_default_to_the_column_names_when_everything_is_set_by_hand() -> None:
    assert {"dose", "response"} <= set(_texts(_points()))
    blank = _points().guide(axis="x", title="").guide(axis="y", title="Change")
    assert "dose" not in _texts(blank) and "Change" in _texts(blank)


def _category_bars(axis: str, margins: dict[str, float], **guide: object) -> ff.FigureBuilder:
    arms = ff.band(["Placebo", "High dose"])
    fields = {"x": "arm", "y": "change"} if axis == "x" else {"x": "change", "y": "arm"}
    return (
        ff.Figure({"arm": ["Placebo", "High dose"], "change": [3.0, 5.0]}).size(3, 2.5, unit="in")
        .add(ff.bar(size=20), **fields)
        .scale(x=arms if axis == "x" else _AXIS, y=arms if axis == "y" else _AXIS)
        .frame(**{**_MARGINS, **margins}).guide(axis=axis, title="Treatment", **guide)
    )


@pytest.mark.parametrize("plot", [
    _category_bars("y", {"left": 70}), _category_bars("x", {"bottom": 80}, label_angle=-45),
], ids=["beside", "below rotated"])
def test_a_title_you_set_on_a_category_axis_is_drawn_clear_of_its_labels(plot: ff.FigureBuilder) -> None:
    assert "Treatment" in _texts(plot)
    ff.check(plot.resolve(), overlaps=True)


def test_a_category_axis_title_that_does_not_fit_is_refused() -> None:
    with pytest.raises(ResolveError, match="outside the physical page"):
        _category_bars("y", {"left": 45}).resolve()


def test_an_error_says_what_went_wrong() -> None:
    with pytest.raises(ResolveError, match="in figure 'plot': .*'missing'"):
        ff.Figure({"x": [1, 2], "y": [1, 2]}, id="plot").add(ff.point(), x="missing", y="y").resolve()


def test_pandas_category_order_is_drawn_and_saved(tmp_path: Path) -> None:
    pd = pytest.importorskip("pandas")
    order = ["Placebo", "Low", "High"]
    table = pd.DataFrame({
        "arm": pd.Categorical(["High", "Low", "Placebo"], [*order, "Ann Example"]),
        "id": ["a", "b", "c"], "x": [1.0, 2.0, 3.0], "y": [3.0, 2.0, 1.0],
    })
    colored = ff.Figure(table, id="colored").add(ff.point(), x="x", y="y", color="arm")
    bars = ff.Figure(table, id="bars").add(ff.bar(), x="arm", y="y")
    panels = ff.Figure(table, id="panels").add(ff.point(), key="id", x="x", y="y").facet("arm", cols=3)
    for plot in (colored, bars, panels):
        assert [text for text in _texts(plot) if text in order] == order
        saved = plot.save_spec(tmp_path)
        assert "Ann Example" not in saved.read_text()
        assert type(plot).load(saved).to_svg() == plot.to_svg()


_ROWS = {"x": [1.0, 2.0, 3.0], "y": [2.0, 4.0, 3.0], "group": ["a", "b", "a"], "name": ["one", "two", "three"]}


def _plain(**columns: list) -> ff.FigureBuilder:
    return ff.Figure({**_ROWS, **columns}, id="plot")


def test_each_layer_uses_its_own_key_column() -> None:
    plot = _plain().add(ff.line(), x="x", y="y").add(ff.point(), x="x", y="y", key="name")
    assert 'data-key="two"' in plot.scale(x=_AXIS, y=_AXIS).frame(**_MARGINS).to_svg()
    with pytest.raises(ResolveError, match="no column 'missing'"):
        _plain().add(ff.line(), x="x", y="y").add(ff.point(), x="x", y="y", key="missing").resolve()


def test_a_reference_line_can_be_named_without_a_column_of_that_name() -> None:
    plot = _plain().add(ff.rule(), y=ff.val(2.0), key="threshold").scale(x=_AXIS, y=_AXIS).frame(**_MARGINS)
    assert "threshold" in plot.to_svg()


def test_a_skipped_point_has_no_label() -> None:
    plot = (
        _plain(group=["a", "", "a"]).add(ff.point(), key="name", x="x", y="y", color="group")
        .scale(x=ff.linear().nice(5), y=ff.linear().nice(5), color=ff.categorical(blank="skip"))
        .annotate(ff.direct_labels(text="name"))
    )
    assert {"one", "three"} <= set(_texts(plot))
    assert "two" not in _texts(plot)


def test_a_transformed_plot_uses_its_axis_settings() -> None:
    plot = _plain().hist("x", count=2).scale(x=_AXIS, y=_AXIS).frame(**_MARGINS)
    settings = ({"ticks": False}, {"label_size": 14}, {"label_gap": 20})
    assert all(plot.guide(axis="y", **setting).to_svg() != plot.to_svg() for setting in settings)


def test_axis_settings_on_an_automatic_plot() -> None:
    plot = _plain().add(ff.point(), x="x", y="y", color="group")
    plot.guide(axis="y", label_size=16).resolve()  # the axis makes room for larger labels
    assert "Last" in _texts(plot.guide(axis="x", title="First").guide(axis="x", title="Last"))
    counted = [plot.scale(x=ff.linear().nice(n), y=ff.linear().nice(n)).to_svg() for n in (2, 10)]
    assert counted[0] != counted[1]


def test_labels_must_name_a_layer_that_exists() -> None:
    plot = _plain().add(ff.point(), key="name", x="x", y="y").annotate(ff.direct_labels(text="name", from_layer=7))
    with pytest.raises(ResolveError, match="from_layer"):
        plot.resolve()


def test_saving_to_a_file_name_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="takes a folder"):
        _plain().add(ff.bar(), x="name", y="y").save_spec(tmp_path / "figure.json")
    assert not list(tmp_path.iterdir())
