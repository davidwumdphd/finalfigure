"""Measure aligned panels from their rendered spines, including scatters without clips."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

import pytest

import finalfigure as ff
from finalfigure import geom
from finalfigure.layout import (
    PanelReport,
    PanelTarget,
    Rect,
    RectSides,
)
from finalfigure.resolve import ResolveError, resolve
from finalfigure.resolve.assembly import _own_names
from finalfigure.resolve.pipeline import PanelTargetUnsupported
from finalfigure.resolve import page as page_mod
from finalfigure.spec import nodes

from _marks_cases import _declared_child, _figures, _spine_rect
from test_page_resolve import _cell, _page

SLOT_W = 234.0
SLOT_H = 216.0

LINE_NATURAL = (63.52490234375, 12.0, 158.47509765625, 162.0)
# Each side needs the larger inset of the two children.
ROW_TARGET = (63.52490234375, 12.0, 103.34228515625, 162.0)


def _scatter(child_id: str = "scatter-a", width: float = SLOT_W) -> nodes.Figure:
    """A supported direct-label scatter: the acceptance page's left child."""
    return (
        ff.Figure(
            {
                "model": ["model-a", "model-b", "model-c", "model-d"],
                "org": ["Acme", "Beacon", "Cedar", "Solo"],
                "precision": [0.62, 0.78, 0.71, 0.44],
                "recall": [0.51, 0.66, 0.74, 0.40],
            },
            id=child_id,
        ).theme("default")
        .size(width, SLOT_H, "pt")
        .add(ff.point(r=3.0), key="model", x="precision", y="recall", color="org")
        .scale(
            x=ff.linear().nice(5),
            y=ff.linear().nice(5),
            color=ff.categorical("org"),
        )
        .guide(axis="x", title="precision")
        .guide(axis="y", title="recall")
        .guide(legend="color")
        .annotate(ff.direct_labels(text="model", id="model-labels"))
        .spec()
    )


def _line(
    child_id: str = "line-b",
    scale: float = 50000.0,
    width: float = SLOT_W,
) -> nodes.Figure:
    # Larger values widen the y tick labels and the left gutter.
    return (
        ff.Figure(
            {
                "t": [0.0, 1.0, 2.0, 3.0, 4.0, 5.0],
                "value": [v * scale for v in (0.10, 0.35, 0.28, 0.61, 0.55, 0.80)],
            },
            id=child_id,
        ).theme("default")
        .size(width, SLOT_H, "pt")
        .add(ff.line(), x="t", y="value")
        .spec()
    )


def _short_line(child_id: str, height: float = 180.0) -> nodes.Figure:
    """An automatic line at the row width but a shorter cell."""
    return (
        ff.Figure(
            {
                "t": [0.0, 1.0, 2.0, 3.0],
                "value": [0.10, 0.35, 0.28, 0.61],
            },
            id=child_id,
        ).theme("default")
        .size(SLOT_W, height, "pt")
        .add(ff.line(), x="t", y="value")
        .spec()
    )


def _legend_point(child_id: str = "point-a", width: float = 300.0) -> nodes.Figure:
    """An automatic point plot carrying a categorical colour legend.

    Its legend title reserves `label_size_pt + _LEGEND_TITLE_DY` = 17.0pt at the
    TOP, which a legendless sibling does not, and that is the 17.000pt vertical
    offset that per-axis alignment exists to close.
    """
    return (
        ff.Figure(
            {
                "m": ["a", "b", "c", "d"],
                "g": ["x", "y", "z", "x"],
                "x": [0.1, 0.4, 0.7, 0.95],
                "y": [0.2, 0.5, 0.35, 0.9],
            },
            id=child_id,
        ).theme("default")
        .size(width, SLOT_H, "pt")
        .add(ff.point(), key="m", x="x", y="y", color="g")
        .spec()
    )


def _facet_child(child_id: str = "facet-c") -> nodes.Figure:
    """An automatic facet: a resolver that builds its own panel grid."""
    return (
        ff.Figure(
            {
                "m": ["a", "b", "c", "d", "e", "f"],
                "g": ["p", "p", "q", "q", "r", "r"],
                "x": [0.1, 0.4, 0.7, 0.95, 0.3, 0.6],
                "y": [0.2, 0.5, 0.35, 0.9, 0.4, 0.7],
            },
            id=child_id,
        ).theme("default")
        .size(SLOT_W, SLOT_H, "pt")
        .add(ff.point(), key="m", x="x", y="y")
        .facet("g", cols=2)
        .spec()
    )


def _row_page(
    cells: list[nodes.Figure],
    *,
    gap: float = 36.0,
    letters: nodes.PanelLetters | None = None,
    page_id: str = "aligned",
    size: tuple[float, float] = (612.0, 792.0),
) -> nodes.Page:
    return _page(
        [(gap, [_cell(child) for child in cells])],
        size=size,
        letters=letters,
        page_id=page_id,
        theme_ref="default",
    )


def _declared_transform(child_id: str) -> nodes.Figure:
    """A real Regress transform on the fully declared cartesian path."""
    return (
        ff.Figure(
            {
                "dose": [0.0, 1.0, 2.0, 3.0],
                "response": [1.0, 2.0, 1.5, 3.5],
            },
            id=child_id,
        ).theme("default")
        .size(406.0, 267.0, unit="pt")
        .add(
            ff.line(width=1.5),
            ff.regress("dose", "response"),
            x="x",
            y="fit",
        )
        .scale(
            x=ff.linear(
                domain=[0.0, 3.0],
                ticks=[0.0, 1.5, 3.0],
                tick_labels=["0", "1.5", "3"],
            ),
            y=ff.linear(
                domain=[0.0, 4.0],
                ticks=[0.0, 2.0, 4.0],
                tick_labels=["0", "2", "4"],
            ),
        )
        .frame(left=41.0, right=15.0, top=10.0, bottom=37.0)
        .guide(axis="x", title="dose")
        .guide(axis="y", title="response")
        .spec()
    )


def _solo_shape(fig: nodes.Figure) -> tuple:
    """One figure resolved ALONE, namespaced exactly as a page namespaces it.

    The witness for "resolved naturally at its slot": a child that took the
    unaligned path is indistinguishable from the same figure resolved on its own.
    """
    root = _own_names(resolve(fig, root=Path(".")).root, fig.id)
    return (root.items, root.transform, root.clip)


def _page_shape(group: geom.Group) -> tuple:
    return (group.items, group.transform, group.clip)


# the acceptance pair


def test_two_heterogeneous_children_resolve_to_the_identical_plot_rect() -> None:
    """Requirement 9, measured from the assembled page rather than from a report."""
    doc = resolve(
        _row_page([_scatter(), _line()], letters=nodes.PanelLetters()),
        root=Path("."),
    )
    frames = [_spine_rect(group) for _pos, group in _figures(doc)]
    assert len(frames) == 2
    assert frames[0] == frames[1]
    assert frames[0] == ROW_TARGET
    # Both children sit at the same row top, so one child-local rect means
    # identical panel size and identical top and bottom edges on the canvas.
    assert {pos.y for pos, _group in _figures(doc)} == {72.099609375}


# which rows align, per axis


def test_same_height_row_aligns_y_and_preserves_widths() -> None:
    wide, narrow = _legend_point(), _line(width=168)
    assert _spine_rect(resolve(wide, root=Path(".")).root) == (
        48.85595703125, 29.0, 207.0859375, 145.0
    )
    assert _spine_rect(resolve(narrow, root=Path(".")).root) == (
        63.52490234375, 12.0, 92.47509765625, 162.0
    )
    page = _row_page([wide, narrow], letters=nodes.PanelLetters(), page_id="samehigh")
    placed = _figures(resolve(page, root=Path(".")))
    assert [_spine_rect(group) for _, group in placed] == [
        (48.85595703125, 29.0, 207.0859375, 145.0),
        (63.52490234375, 29.0, 92.47509765625, 145.0),
    ]
    assert {pos.y + 29.0 for pos, _ in placed} == {101.099609375}


def test_same_width_row_aligns_x_and_preserves_heights() -> None:
    tall, short = _line(), _short_line("short-b")
    natural = _spine_rect(resolve(short, root=Path(".")).root)
    assert LINE_NATURAL[0] - natural[0] == natural[2] - LINE_NATURAL[2] == 14.6689453125
    doc = resolve(_row_page([tall, short]), root=Path("."))
    assert [_spine_rect(group) for _, group in _figures(doc)] == [
        LINE_NATURAL, (LINE_NATURAL[0], natural[1], LINE_NATURAL[2], natural[3])
    ]


# unalignable children


@pytest.mark.parametrize("left,right,expected", [
    (_scatter(), _line(), [ROW_TARGET, ROW_TARGET]),
    # A wider facet cannot cancel alignment between two narrower siblings.
    (_legend_point(width=216), _line(width=216), [(63.52490234375, 29, 108.4169921875, 145)] * 2),
    (_legend_point(width=216), _line(width=240), [
        (48.85595703125, 29, 123.0859375, 145),
        (63.52490234375, 29, 164.47509765625, 145),
    ]),
    (_legend_point(width=SLOT_W), _short_line("line-b"), [
        (48.85595703125, 29, 141.0859375, 145),
        (48.85595703125, 12, 141.0859375, 126),
    ]),
])
def test_only_participating_children_determine_shared_extents(
    left: nodes.Figure, right: nodes.Figure, expected: list[tuple],
) -> None:
    facet = _facet_child()
    children = [facet, left, right]
    doc = resolve(_row_page(children, gap=24, size=(900, 500)), root=Path("."))
    placed = _figures(doc)
    assert [(pos.y, group.id) for pos, group in placed] == [
        (54, f"fig/{child.id}") for child in children
    ]
    _, untouched = placed.pop(0)
    assert _page_shape(untouched) == _solo_shape(facet)
    assert [_spine_rect(group) for _, group in placed] == expected


def test_two_declared_transform_children_participate_in_page_alignment() -> None:
    doc = resolve(
        _row_page(
            [
                _declared_transform("transform-a"),
                _declared_transform("transform-b"),
            ],
            page_id="transform-pair",
            size=(1000.0, 500.0),
        ),
        root=Path("."),
    )

    frames = [_spine_rect(group) for _pos, group in _figures(doc)]
    assert frames == [(41.0, 10.0, 350.0, 220.0)] * 2


def test_a_declared_frame_that_cannot_reach_the_row_y_raises_even_unequal() -> None:
    """The cost of per-axis alignment, pinned.

    A declared frame beside a narrower automatic child shares a height with it, so
    the row negotiates y, and a frame whose top and bottom insets do not dominate
    the row cannot reach the candidate and the page is not emitted.
    """
    page = _row_page(
        [
            _declared_child("d-a", 300, SLOT_H).clone(theme_ref="default"),
            _line("line-b", width=168.0),
        ],
        page_id="declraise",
    )
    with pytest.raises(ResolveError) as exc_info:
        resolve(page, root=Path("."))
    message = str(exc_info.value.__cause__)
    assert "page row 0 cannot line up its plots" in message
    assert "'d-a' has a frame(...) that does not match" in message


# termination is enforced, not proved


@dataclass
class _Stub:
    """A child whose required insets are whatever the test says they are."""

    required: tuple[RectSides, ...]
    calls: int = 0

    def next(self) -> RectSides:
        value = self.required[min(self.calls, len(self.required) - 1)]
        self.calls += 1
        return value


def _target_rect(target: PanelTarget, usable: Rect) -> Rect:
    """The rect a stubbed child would emit for `target`: the caller's floats on
    a constrained axis, `usable` on a free one, which is what a real resolver's
    single free-axis evaluation degenerates to when it has no chrome."""
    x, w = target.x if target.x is not None else (usable.x, usable.w)
    y, h = target.y if target.y is not None else (usable.y, usable.h)
    return Rect(x, y, w, h)


def _stub_children(
    stubs: dict[str, _Stub],
    *,
    unsupported: frozenset[str] = frozenset(),
):
    usable = Rect(12.0, 12.0, 210.0, 192.0)

    def fake(slot, root, theme, target):
        if slot.cell.figure.id in unsupported:
            raise PanelTargetUnsupported(slot.cell.figure.id)
        stub = stubs[slot.cell.figure.id]
        report = PanelReport(
            panel=Rect(0, 0, 1, 1),
            honored=False,
            required=stub.next(),
            usable=usable,
        )
        return (None, report)

    return fake


_CHANGING = [RectSides(10 + 3 * step, 5, 10 + 3 * step, 5) for step in range(12)]


@pytest.mark.parametrize("insets,details", [
    ([RectSides(left, 30 - left, 0, 30) for left in (20, 10, 20)],
     ["no shared size", "'scatter-a' needs 10.000pt more on the left"]),
    (_CHANGING, ["no shared size", "3.000pt more on the left, 3.000pt more on the top"]),
    ([RectSides(150, 150, 0, 5)], ["leave no room"]),
])
def test_alignment_failure_names_only_figures_being_aligned(
    insets: list[RectSides], details: list[str],
) -> None:
    children = [_scatter(), _line(), _facet_child()]
    fake = _stub_children(
        {"scatter-a": _Stub(tuple(insets)), "line-b": _Stub((RectSides(5, 5, 0, 5),))},
        unsupported=frozenset({"facet-c"}),
    )
    with patch.object(page_mod, "_resolve_child_aligned", fake), pytest.raises(ResolveError) as exc:
        resolve(_row_page(children, gap=24, size=(900, 500)), root=Path("."))
    message = str(exc.value.__cause__)
    for detail in details:
        assert detail in message
    assert "facet-c" not in message


def test_a_row_of_unequal_widths_reports_only_vertical_shortfalls() -> None:
    page = _row_page([_scatter(width=200), _line(width=268)])
    fake = _stub_children({
        "scatter-a": _Stub(tuple(_CHANGING)), "line-b": _Stub((RectSides(60, 60, 0, 5),)),
    })
    with patch.object(page_mod, "_resolve_child_aligned", fake), pytest.raises(ResolveError) as exc:
        resolve(page, root=Path("."))
    message = str(exc.value.__cause__)
    assert "more on the top" in message and "more on the left" not in message
