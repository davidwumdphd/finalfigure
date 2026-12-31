"""The opt-in checks on a finished drawing: type sizes, overlapping text, trimmed marks."""

from __future__ import annotations

import json
import math

import pytest

import finalfigure as ff
from finalfigure.geom import RGB, Document, Group, Markers, Path, Pos, Rect, Symbol, Transform
from finalfigure.resolve import ResolveError
from finalfigure.spec.validate import SpecValueError


def _figure(*, top: float = 1.0) -> ff.Figure:
    data = ff.InlineData(columns={"k": ("a", "b"), "x": (0.0, 1.0), "y": (0.0, top)},
                         dtypes={"k": "str", "x": "f64", "y": "f64"})
    ticks = {"ticks": [0.0, 1.0], "tick_labels": ["low", "high"]}
    return (
        ff.Figure(data, id="checked")
        .size(200.0, 150.0, unit="pt")
        .theme("house")
        .add(ff.line(), key="k", x="x", y="y")
        .scale(x=ff.linear(domain=[0.0, 1.0], **ticks), y=ff.linear(domain=[0.0, 1.0], **ticks))
        .frame(left=50.0, right=20.0, top=20.0, bottom=40.0)
        .guide(axis="x", title="Across").guide(axis="y", title="Up").guide(legend="none")
    )


def _note(fig: ff.Figure, content: str, *, dy: float = 0.0, angle: float = 0.0, size: float = 7.0) -> ff.Figure:
    mark = ff.text(content=content, dy=dy, angle=angle, size=size)
    return fig.add(mark, x=ff.val(0.5), y=ff.val(0.5))


def _problem(fig: ff.Figure | ff.PageBuilder) -> str:
    with pytest.raises(ResolveError) as caught:
        fig.resolve()
    return str(caught.value.__cause__)


def test_a_figure_that_keeps_every_rule_resolves_unchanged() -> None:
    fig = _note(_figure(), "middle")
    assert fig.checks(type_sizes=[7, 8], overlaps=True, trimmed=True).to_svg() == fig.to_svg()


def test_a_type_size_off_the_list_is_named() -> None:
    problem = _problem(_note(_figure(), "stray", size=9.6).checks(type_sizes=[7, 8]))
    assert problem == "type size 9.6 ('stray') is not one of 7, 8"


def test_overlapping_text_is_found_only_when_the_ink_meets() -> None:
    crowded = _note(_note(_figure(), "first"), "second", dy=3.0)
    assert _problem(crowded.checks(overlaps=True)) == "text 'first' overlaps 'second'"
    _note(_note(_figure(), "first"), "second", dy=9.0).checks(overlaps=True).resolve()


def test_slanted_neighbors_whose_bounding_boxes_meet_do_not_overlap() -> None:
    slanted = _note(_note(_figure(), "a long label", angle=45.0), "a long label", dy=14.0, angle=45.0)
    slanted.checks(overlaps=True).resolve()


def test_a_mark_cut_off_at_the_plot_edge_is_found() -> None:
    assert "past its plot area" in _problem(_figure(top=1.2).checks(trimmed=True))
    _figure(top=1.2).resolve()


def test_one_error_lists_every_problem() -> None:
    fig = _note(_note(_figure(top=1.2), "one", size=9.0), "two", size=9.0)
    assert len(_problem(fig.checks(type_sizes=[7, 8], overlaps=True, trimmed=True)).splitlines()) == 3


def test_a_page_checks_its_letters_and_every_panel() -> None:
    page = ff.page(id="sheet", size=(200.0, 200.0), unit="pt", labels="a", label_size=14.0).row(
        [_figure()], widths=[200.0], height=150.0, unit="pt")
    page.checks(type_sizes=[7, 8, 14]).resolve()
    assert "type size 14 ('a')" in _problem(page.checks(type_sizes=[7, 8]))


def test_checks_survive_a_saved_spec_and_stay_out_of_one_without_them(tmp_path) -> None:
    checked = _figure().checks(type_sizes=[7, 8], overlaps=True)
    path = checked.save(tmp_path)
    assert json.loads(path.read_text())["checks"] == {"type_sizes": [7, 8], "overlaps": True}
    assert ff.FigureBuilder.load(path).to_json() == checked.to_json()
    assert "checks" not in _figure().to_json()


@pytest.mark.parametrize("asked", [{"type_sizes": []}, {"type_sizes": [0]}, {"overlaps": "yes"}])
def test_a_check_that_cannot_run_is_refused(asked: dict) -> None:
    with pytest.raises(SpecValueError, match="checks"):
        _figure().checks(**asked)


def test_checked_type_cannot_be_enlarged_at_export() -> None:
    fig = _figure().checks(type_sizes=[7, 8])
    assert fig.to_svg(width_pt=200.0) == fig.to_svg()
    for export in (ff.to_svg, ff.to_pdf):
        with pytest.raises(ValueError, match="2 times the size"):
            export(fig, width_pt=400.0)
        for holder in (ff.compose([[fig]]), ff.page(size="letter").row([fig], widths=[3], height=3)):
            with pytest.raises(ValueError, match="times the size"):
                export(holder, width_pt=300.0)


def _clipped_dot(x: float, turn: Transform) -> Document:
    dot = Path(("M", "L", "L", "L", "Z"), (-4.0, -4.0, 4.0, -4.0, 4.0, 4.0, -4.0, 4.0), RGB(0.0, 0.0, 0.0), None)
    mark = Group("mark", "dots", ((Pos(0.0, 0.0), Markers("dot", ((x, 0.0),))),))
    panel = Group("panel", "panel", ((Pos(0.0, 0.0), mark),), turn, Rect(-20.0, -20.0, 40.0, 40.0))
    return Document(100.0, 100.0, Group("root", "root", ((Pos(0.0, 0.0), panel),)), (Symbol("dot", dot),))


@pytest.mark.parametrize("degrees", [0.0, 45.0])
def test_trimming_counts_the_whole_marker_at_any_angle(degrees: float) -> None:
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    turn = Transform(c, s, -s, c, 50.0, 50.0)
    ff.check(_clipped_dot(16.0, turn), trimmed=True)
    with pytest.raises(ValueError, match="1.0pt past"):
        ff.check(_clipped_dot(17.0, turn), trimmed=True)
