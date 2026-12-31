"""Geometry and render assertions for automatic marks."""

from collections.abc import Iterator
from typing import TypeVar

import pytest

import finalfigure as ff
from finalfigure.geom import Document, GlyphRun, Group, Markers, Path, Pos, Rect
from finalfigure.resolve import ResolveError
from finalfigure.spec.nodes import Figure

T = TypeVar("T")


def _walk(group: Group) -> Iterator[tuple[Group, object]]:
    """Every item below ``group`` with the group that holds it."""
    for _, item in group.items:
        yield group, item
        if isinstance(item, Group):
            yield from _walk(item)


def _items(group: Group, kind: type[T]) -> Iterator[T]:
    return (item for _, item in _walk(group) if isinstance(item, kind))


def _groups(group: Group) -> list[Group]:
    return [group, *_items(group, Group)]


def _texts(group: Group) -> list[str]:
    return [run.text for run in _items(group, GlyphRun)]


def _paths(group: Group) -> list[Path]:
    return list(_items(group, Path))


def _markers(group: Group) -> list[Markers]:
    return list(_items(group, Markers))


def _panel(doc: Document) -> Rect:
    clip = next(g.clip for g in _groups(doc.root) if g.id == "panel" and g.role == "panel")
    assert isinstance(clip, Rect)
    return clip


def _figures(doc: Document) -> list[tuple[Pos, Group]]:
    """Each figure on a page and where it sits."""
    return [(pos, item) for pos, item in doc.root.items if isinstance(item, Group) and item.role == "figure"]


def _spine_rect(figure: Group) -> tuple[float, float, float, float]:
    """The plot area between the two axis lines, which each axis group draws first."""
    def spine(axis: str) -> tuple[float, ...]:
        group = next(g for g in _items(figure, Group) if (g.id + "/").startswith(f"{axis}/"))
        return next(_items(group, Path)).points

    left, _, right, _ = spine("axis-x")
    _, top, _, bottom = spine("axis-y")
    return left, top, right - left, bottom - top


def _bar_path(doc: Document, key: str) -> Path:
    mark = next(g for g in _groups(doc.root) if g.role == "mark" and g.id == key)
    path, = _paths(mark)
    return path


def _bounds(path: Path) -> tuple[float, float, float, float]:
    xs, ys = path.points[::2], path.points[1::2]
    return min(xs), min(ys), max(xs), max(ys)


def _declared_child(
    child_id: str, w: float, h: float, *, fill: str = "#123456",
    frame: tuple[float, float, float, float] = (10, 10, 10, 10),
) -> Figure:
    """One point in a declared frame, with no axes, legend or text."""
    return (
        ff.Figure({"id": [f"{child_id}/p"], "x": [0.5], "y": [0.5]}, id=child_id)
        .size(w, h, "pt")
        .add(ff.point(fill=fill), key="id", x="x", y="y")
        .scale(
            x=ff.linear(domain=[0.0, 1.0], ticks=[], tick_labels=[]),
            y=ff.linear(domain=[0.0, 1.0], ticks=[], tick_labels=[]),
        )
        .frame(*frame)
        .guide(axis="none")
        .guide(grid="none")
        .guide(legend="none")
        .spec()
    )


def assert_rejected(plot: ff.FigureBuilder, message: str) -> None:
    with pytest.raises(ResolveError) as error:
        plot.resolve()
    cause = error.value.__cause__
    assert isinstance(cause, (TypeError, ValueError))
    assert message in str(cause)
