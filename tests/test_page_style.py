"""Page defaults inherit at resolution without rewriting captured figures."""

from __future__ import annotations


import pytest

from _marks_cases import _walk
import finalfigure as ff
from finalfigure import geom
from finalfigure.spec import nodes


def _child(child_id: str) -> ff.Figure:
    return (
        ff.Figure({"id": ["a", "b"], "name": ["Alpha", "Beta"],
                   "x": [0.25, 0.65], "y": [0.3, 0.6]}, id=child_id)
        .add(ff.line(width=1.25), key="id", x="x", y="y")
        .add(ff.point(r=2.5), key="id", x="x", y="y")
        .add(ff.text(content="Note", size=8, id="note"),
             x=ff.val(0.5), y=ff.val(0.9))
        .scale(
            x=ff.linear(domain=[0, 1], ticks=[0, 0.5, 1], tick_labels=["0%", "50%", "100%"]),
            y=ff.linear(domain=[0, 1], ticks=[0, 0.5, 1], tick_labels=["0", "0.5", "1"]),
        )
        .frame(left=50, right=40, top=30, bottom=50)
        .guide(axis="x", title="Horizontal")
        .guide(axis="y", title="Vertical")
        .annotate(ff.direct_labels(id="names", text="name", from_layer=1))
    )


def _page(*children: ff.Figure | nodes.Figure) -> ff.PageBuilder:
    return ff.page(size="letter", margins=0.5, labels="A").row(
        children or [_child("left"), _child("right")],
        widths=[3.5] * (len(children) or 2), height=3.5, gap=0.5,
    )


def _panel(doc: geom.Document, child_id: str) -> geom.Group:
    return next(item for _, item in doc.root.items
                if isinstance(item, geom.Group) and item.id == f"fig/{child_id}")


def _runs(group: geom.Group) -> dict[str, geom.GlyphRun]:
    return {item.text: item for _, item in _walk(group)
            if isinstance(item, geom.GlyphRun)}


def test_page_styles_all_eight_sizes_and_preserves_authored_children() -> None:
    original = _page()
    before = original.to_json()
    styled = original.style(
        label_size_pt=11, tick_label_size_pt=7, title_size_pt=9,
        axis_width_pt=2, gridline_width_pt=0.75, leader_width_pt=1.5,
        point_radius_pt=4, line_width_pt=3,
    )
    doc = styled.resolve()
    for child_id in ("left", "right"):
        panel = _panel(doc, child_id)
        runs = _runs(panel)
        assert runs["Alpha"].size == runs["Beta"].size == runs["Note"].size == 11
        assert runs["50%"].size == runs["0.5"].size == 7
        assert runs["Horizontal"].size == runs["Vertical"].size == 9
        for selector, width in (
            (lambda group: group.role == "mark", 3),
            (lambda group: group.id.startswith("axis-"), 2),
            (lambda group: group.id.startswith("grid"), 0.75),
            (lambda group: group.id == "labels", 1.5),
        ):
            paths = [item for group, item in _walk(panel)
                     if selector(group) and isinstance(item, geom.Path)]
            assert paths
            assert all(path.stroke.width == width for path in paths)
    assert doc.symbols
    for symbol in doc.symbols:
        assert max(symbol.path.points[::2]) - min(symbol.path.points[::2]) == pytest.approx(8)
    letters = [item for group, item in _walk(doc.root)
               if group.id.startswith("panel-label/") and isinstance(item, geom.GlyphRun)]
    assert len(letters) == 2
    assert all(run.size == 10 for run in letters)
    assert original.to_json() == before
    assert styled.to_json()["rows"] == before["rows"]


@pytest.mark.parametrize("style", [
    {"label_size_pt": True},
    {"label_size_pt": 0},
    {"unknown": 1},
])
def test_invalid_page_style_rejected_on_builder_and_wire(style: dict) -> None:
    with pytest.raises((TypeError, ValueError)):
        _page().style(**style)
    payload = _page().to_json()
    payload["style"] = style
    with pytest.raises((TypeError, ValueError)):
        nodes.page_from_json(payload)


def test_print_width_preserves_page_drawing() -> None:
    page = _page()
    svg = page.to_svg(width_pt=468)
    assert 'width="468pt" height="605.647pt"' in svg
    assert svg.split("viewBox=")[1] == page.to_svg().split("viewBox=")[1]

    pdf = page.to_pdf(width_pt=468)
    assert b"/MediaBox [0 0 468 605.647059]" in pdf
    matrix = b"0.764706 0 0 -0.764706 0 605.647059 cm"
    drawing = pdf.split(matrix, 1)[1].split(b"endstream", 1)[0]
    assert drawing == page.to_pdf().split(b"1 0 0 -1 0 792 cm", 1)[1].split(b"endstream", 1)[0]


@pytest.mark.parametrize("width", [True, 0.0001, float("nan")])
def test_print_width_rejects_invalid_sizes(width: float) -> None:
    with pytest.raises(ValueError, match="width_pt"):
        _page().to_pdf(width_pt=width)
