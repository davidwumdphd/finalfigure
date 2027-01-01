"""Axis spacing, label size and label flush, declared on a guide (Vega's labelPadding,
titlePadding, labelFontSize and labelFlush). Each defaults to the theme's behaviour."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

import finalfigure as ff
from finalfigure.geom import GlyphRun, Group, Path as Shape
from finalfigure.resolve import ResolveError, resolve
from finalfigure.spec import nodes
from finalfigure.spec.validate import SpecValueError
from finalfigure.text import measure_pt
from finalfigure.fonts import inter_static
from finalfigure.theme import ResolvedTheme, theme_house


def _figure(**y_guide: object) -> ff.Figure:
    data = ff.InlineData(columns={"k": ("a", "b"), "x": (0.0, 1.0), "y": (0.0, 1.0)},
                         dtypes={"k": "str", "x": "f64", "y": "f64"})
    return (
        ff.Figure(data, id="spacing")
        .size(300.0, 200.0, unit="pt")
        .theme("default")
        .add(ff.point(), key="k", x="x", y="y")
        .scale(x=ff.linear(domain=[0.0, 1.0], ticks=[0.0, 0.5, 1.0], tick_labels=["0", "mid", "1"]),
               y=ff.linear(domain=[0.0, 1.0], ticks=[0.0, 1.0], tick_labels=["low", "high"]))
        .frame(left=60.0, right=20.0, top=10.0, bottom=40.0)
        .guide(axis="x", title="X", **{k: v for k, v in y_guide.items() if k == "label_flush"})
        .guide(axis="y", title="Y", **{k: v for k, v in y_guide.items() if k != "label_flush"})
        .guide(legend="none")
    )


def _runs(fig: ff.Figure) -> dict[str, tuple[float, float, float]]:
    doc = resolve(fig.spec(), root=Path("."))
    out: dict[str, tuple[float, float, float]] = {}

    def walk(group: Group, ox: float, oy: float) -> None:
        for pos, item in group.items:
            if isinstance(item, GlyphRun):
                out[item.text] = (ox + pos.x, oy + pos.y, item.size)
            elif isinstance(item, Group):
                walk(item, ox + pos.x, oy + pos.y)

    walk(doc.root, 0.0, 0.0)
    return out


def _y_title_anchor(fig: ff.Figure) -> float:
    doc = resolve(fig.spec(), root=Path("."))

    def walk(group: Group) -> float | None:
        for _pos, item in group.items:
            if isinstance(item, Group):
                if item.id.startswith("axis-y-title"):
                    return item.transform.e
                found = walk(item)
                if found is not None:
                    return found
        return None

    found = walk(doc.root)
    assert found is not None
    return found


def test_label_gap_moves_the_labels_and_the_title_follows() -> None:
    size = _runs(_figure())["high"][2]
    width = measure_pt(inter_static(), "high", size)
    default = _runs(_figure())["high"][0] + width
    tight = _runs(_figure(label_gap=2.0))["high"][0] + width
    assert tight == 58.0
    assert tight - default == _y_title_anchor(_figure(label_gap=2.0)) - _y_title_anchor(_figure())


def test_title_gap_moves_only_the_title() -> None:
    assert _runs(_figure(title_gap=9.0))["high"] == _runs(_figure())["high"]
    assert _y_title_anchor(_figure()) - _y_title_anchor(_figure(title_gap=9.0)) == (
        9.0 - resolve_title_gap())


def resolve_title_gap() -> float:
    from finalfigure.theme import resolve_theme

    return resolve_theme("default").title_gap_pt


def test_label_flush_keeps_the_end_labels_inside_the_panel() -> None:
    size = _runs(_figure())["mid"][2]
    first, last = "0", "1"
    centred = _runs(_figure())
    flush = _runs(_figure(label_flush=True))
    assert flush["mid"] == centred["mid"]
    assert flush[first][0] == 60.0
    assert flush[last][0] == 280.0 - measure_pt(inter_static(), last, size)


def test_the_options_survive_a_saved_spec() -> None:
    y_axis = nodes.Guide(kind="axis", channel="y", label_gap=1.5, title_gap=2.5, label_size=12.0)
    x_axis = nodes.Guide(kind="axis", channel="x", label_flush=True)
    for guide in (y_axis, x_axis):
        saved = guide.to_wire()
        assert nodes.Guide.from_wire(saved).to_wire() == saved
    assert x_axis.to_wire()["label_flush"] is True
    assert "label_gap" not in nodes.Guide(kind="axis", channel="y").to_wire()


def test_a_saved_spec_cannot_carry_an_unread_option() -> None:
    with pytest.raises(SpecValueError, match="label_size"):
        nodes.Guide.from_wire({"kind": "axis", "channel": "x", "label_size": 30.0})


def test_a_layout_that_ignores_axis_options_fails_rather_than_drops_them() -> None:
    data = ff.InlineData(columns={"k": ("a", "b"), "x": ("p", "q"), "y": (1.0, 2.0)},
                         dtypes={"k": "str", "x": "str", "y": "f64"})
    fig = (ff.Figure(data, id="bars").size(300.0, 200.0, unit="pt").theme("default")
           .add(ff.bar(), x="x", y="y").guide(axis="y", label_gap=2.0))
    from finalfigure.resolve import _reject_unread_guide_options

    with pytest.raises(ValueError, match="label_gap"):
        _reject_unread_guide_options(fig.spec())


def _strokes(fig: ff.Figure, axis: str, theme: ResolvedTheme | None = None) -> list[tuple[float, float]]:
    """Each axis line's length and thickness: the spine first, then its ticks."""
    group = next(item for _, item in resolve(fig.spec(), root=Path("."), theme=theme).root.items
                 if isinstance(item, Group) and item.id.startswith(f"axis-{axis}"))
    lines = [item for _, item in group.items if isinstance(item, Shape)]
    return [(abs(p.points[2] - p.points[0]) + abs(p.points[3] - p.points[1]), p.stroke.width)
            for p in lines]


@pytest.mark.parametrize("axis", ["x", "y"])
def test_tick_length_and_width_change_one_axis_and_not_its_line(axis: str) -> None:
    other = "y" if axis == "x" else "x"
    plain = _figure()
    guides = [g.clone(tick_length=9.0, tick_width=2.5) if g.channel == axis else g
              for g in plain.spec().guides]
    fig = ff.FigureBuilder._wrap(plain.spec().clone(guides=guides))
    spine, *ticks = _strokes(fig, axis)
    assert spine == _strokes(plain, axis)[0]
    assert ticks and all(tick == pytest.approx((9.0, 2.5)) for tick in ticks)
    assert _strokes(fig, other) == _strokes(plain, other)


@pytest.mark.parametrize("axis", ["x", "y"])
def test_category_ticks_do_not_depend_on_inference_on_the_other_axis(axis: str) -> None:
    other = "y" if axis == "x" else "x"
    plot = (ff.Figure({"row": ["A", "B"], "value": [0.3, 0.6]})
            .add(ff.point(), **{axis: "row", other: "value"})
            .scale(**{axis: ff.band(["A", "B"])})
            .frame(left=50, right=20, top=20, bottom=40))
    if axis == "x":
        plot = plot.guide(axis="x", label_angle=-45)
    for labels in (None, ["0", "1"]):
        scale = ff.linear(domain=[0, 1], ticks=[0, 1], tick_labels=labels)
        fig = plot.scale(**{other: scale})
        assert len(_strokes(fig, axis)) == 3
        hidden = fig.guide(axis=axis, ticks=False)
        assert len(_strokes(hidden, axis)) == (1 if axis == "x" else 0)


def test_axis_settings_override_a_theme_that_hides_ticks() -> None:
    theme = replace(theme_house(), show_ticks=False)
    plot = (ff.Figure({"row": ["A", "B"], "value": [0.3, 0.6]})
            .add(ff.point(), x="value", y="row")
            .scale(x=ff.linear(domain=[0, 1], ticks=[0, 1], tick_labels=["0", "1"]), y=ff.band(["A", "B"]))
            .frame(left=50, right=20, top=20, bottom=40))
    assert not _strokes(plot, "y", theme)
    assert len(_strokes(plot.guide(axis="y", ticks=True), "y", theme)) == 3
    sized = plot.guide(axis="y", tick_length=5, tick_width=1.3)
    assert _strokes(sized, "y", theme)[1:] == [(5, 1.3), (5, 1.3)]
    assert len(_strokes(sized, "x", theme)) == 1


def test_shared_facet_axes_follow_the_same_tick_settings() -> None:
    data = {"id": list("abcd"), "panel": ["P", "P", "Q", "Q"], "row": ["A", "B"] * 2, "v": [1, 2, 3, 4]}
    plot = ff.Figure(data).add(ff.point(), key="id", x="v", y="row").facet("panel", cols=2)
    theme = replace(theme_house(), show_ticks=False)
    assert not _strokes(plot.guide(axis="y", ticks=False), "y")
    shown = plot.guide(axis="y", ticks=True)
    assert len(_strokes(shown, "y", theme)) == 3
    assert len(_strokes(shown, "x", theme)) == 1


def test_tick_options_survive_a_saved_spec_and_reject_what_cannot_draw() -> None:
    saved = nodes.Guide(kind="axis", channel="x", tick_length=5.0, tick_width=1.3).to_wire()
    assert nodes.Guide.from_wire(saved).to_wire() == saved
    assert "tick_length" not in nodes.Guide(kind="axis", channel="x").to_wire()
    for bad in ({"tick_length": 0.0}, {"tick_width": -1.0}, {"tick_length": 5.0, "ticks": False}):
        with pytest.raises(SpecValueError, match="tick_"):
            _figure().guide(axis="x", **bad)


def test_tick_options_apply_from_a_later_guide_and_fail_on_an_axis_without_ticks() -> None:
    fig = _figure().guide(axis="x", tick_length=9.0)
    assert all(length == pytest.approx(9.0) for length, _ in _strokes(fig, "x")[1:])
    with pytest.raises(ResolveError) as caught:
        resolve(_figure().guide(axis="none").guide(axis="x", tick_length=9.0).spec(), root=Path("."))
    assert "draws no tick marks" in str(caught.value.__cause__)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"axis": "x", "legend": "color"}, "exactly one"),
        ({"axis": "x", "lable_angle": 45.0}, "lable_angle"),
        ({"legend": "color", "orient": "bottom"}, "top-grid"),
    ],
)
def test_guide_rejects_ambiguous_or_incompatible_options(
    kwargs: dict[str, object],
    message: str,
) -> None:
    with pytest.raises(SpecValueError, match=message):
        ff.Figure({"x": [1]}).guide(**kwargs)
