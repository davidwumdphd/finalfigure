"""Page resolution: layout arithmetic, child equivalence, letters, namespacing."""

from __future__ import annotations

from dataclasses import replace
import importlib
from pathlib import Path

import pytest

from _marks_cases import _declared_child, _figures, _items
from _registry import render_doc_svg

import finalfigure as ff
from _fontfactory import build_test_font, mutate_test_font
from finalfigure import geom, ink
from finalfigure.fonts import inter_static
from finalfigure.resolve import ResolveError, resolve
from finalfigure.resolve.assembly import _own_names
from finalfigure.resolve.page import _resolve_page
from finalfigure.spec import nodes
from finalfigure.text import measure_pt

_BAND_PT = 18.099609375


def _auto_child(
    child_id: str, w: float, h: float, *, fill: str = "#ff0000"
) -> nodes.Figure:
    """A child on the automatic cartesian path: axes, glyph runs, a symbol."""
    return (
        ff.Figure(
            {
                "m": ["a", "b", "c", "d"],
                "x": [0.1, 0.4, 0.7, 0.95],
                "y": [0.2, 0.5, 0.35, 0.9],
            },
            id=child_id,
        )
        .size(w, h, "pt")
        .add(ff.point(fill=fill), key="m", x="x", y="y")
        .spec()
    )


def _cell(fig: nodes.Figure, **kwargs) -> nodes.PageCell:
    return nodes.PageCell(figure=fig, **kwargs)


def _page(
    rows: list[tuple[float, list[nodes.PageCell]]],
    *,
    size: tuple[float, float] = (612.0, 792.0),
    margins: tuple[float, float, float, float] = (54.0, 54.0, 54.0, 54.0),
    row_gap: float = 0.0,
    letters: nodes.PanelLetters | None = None,
    page_id: str = "page",
    **kwargs,
) -> nodes.Page:
    """A typed Page, bypassing PageBuilder so uneven cell heights are authorable."""
    return nodes.Page(
        id=page_id,
        size=nodes.PhysicalSize(size[0], size[1], "pt"),
        margins_pt=list(margins),
        row_gap_pt=row_gap,
        panel_letters=letters,
        rows=[
            nodes.PageRow(gap_pt=gap, cells=cells) for gap, cells in rows
        ],
        **kwargs,
    )


def _runs(group: geom.Group) -> list[geom.GlyphRun]:
    return list(_items(group, geom.GlyphRun))


def _paths(group: geom.Group) -> list[geom.Path]:
    return list(_items(group, geom.Path))


# overflow rejections


def test_width_tolerance_and_cell_provenance() -> None:
    cells = [_cell(_declared_child(name, 234, 216)) for name in ("a", "b")]
    for gap in (36, 36 + 1e-12):
        resolve(_page([(gap, cells)]), root=Path("."))
    with pytest.raises(ResolveError) as exc:
        resolve(_page([(36.000001, cells)], page_id="overflowing"), root=Path("."))
    assert str(exc.value).startswith(
        "while paginating in figure 'overflowing': page row 0 needs 504.000001pt of width"
    )


def _tall_page(height: float, *, letters: nodes.PanelLetters | None) -> nodes.Page:
    return _page(
        [(0.0, [_cell(_declared_child("tall", 234.0, height))])],
        size=(300.0, 200.0),
        margins=(20.0, 20.0, 20.0, 20.0),
        letters=letters,
    )


def test_the_panel_letter_band_participates_in_the_bottom_check() -> None:
    with pytest.raises(ValueError) as exc_info:
        _resolve_page(_tall_page(160.0, letters=nodes.PanelLetters()), Path("."), None)
    message = str(exc_info.value)
    assert "page content needs 178.1pt of height but the page has 160pt" in message
    assert "panel-letter band adds 18.1pt per row" in message


def _missing_data_child(child_id: str, w: float, h: float) -> nodes.Figure:
    return (
        ff.Figure(
            ff.RefData(
                path="missing.csv",
                sha256="0" * 64,
                format="csv",
                dtypes={"x": "f64", "y": "f64"},
            ),
            id=child_id,
        )
        .add(ff.point(), x="x", y="y")
        .size(w, h, "pt")
        .spec()
    )


@pytest.mark.parametrize("explicit", [False, True])
def test_label_width_checked_before_reading_data(tmp_path: Path, explicit: bool) -> None:
    prefix = "Supplementary Figure 12 of the extended data set, panel "
    text = prefix + ("ii" if explicit else "A")
    label = {"panel_label": text} if explicit else {}
    cells = [_cell(_declared_child("a", 234, 216), **label), _cell(_missing_data_child("b", 234, 216))]
    page = _page([(36, cells)], letters=nodes.PanelLetters(prefix=prefix))
    with pytest.raises(ValueError) as exc:
        _resolve_page(page, tmp_path, None)
    advance = measure_pt(inter_static(700), text, 10.0)
    assert advance > 234
    assert str(exc.value) == (
        f"page panel label {text!r} at cell [0,0] (figure 'a') is "
        f"{advance!r}pt wide, exceeding its 234.0pt cell"
    )


def test_page_child_subtree_equals_the_standalone_child_up_to_prefix() -> None:
    left = _auto_child("left", 234.0, 216.0, fill="#ff0000")
    right = _auto_child("right", 234.0, 216.0, fill="#0000ff")
    page = _page(
        [(36.0, [_cell(left), _cell(right)])], letters=nodes.PanelLetters()
    )
    doc = resolve(page, root=Path("."))
    origins = ((54.0, 54.0 + _BAND_PT), (324.0, 54.0 + _BAND_PT))
    for (pos, wrapper), child, origin in zip(
        _figures(doc), (left, right), origins, strict=True
    ):
        standalone = resolve(child, root=Path("."))
        expected = replace(
            _own_names(standalone.root, child.id),
            role="root",
            id="root",
        )
        assert replace(wrapper, role="root", id="root") == expected
        assert (pos.x, pos.y) == origin
        # The slot translation lives on the wrapper Pos, never in a transform.
        assert wrapper.transform == standalone.root.transform
        assert wrapper.clip == standalone.root.clip
        assert [
            symbol
            for symbol in doc.symbols
            if symbol.id.startswith(f"{child.id}/")
        ] == [
            geom.Symbol(f"{child.id}/{symbol.id}", symbol.path)
            for symbol in standalone.symbols
        ]
    assert doc.faces == ()


def test_a_half_width_child_keeps_font_stroke_and_marker_sizes() -> None:
    narrow = _auto_child("plot", 234.0, 216.0)
    wide = _auto_child("plot", 468.0, 216.0)
    doc = resolve(_page([(0.0, [_cell(narrow)])]), root=Path("."))
    wide_doc = resolve(wide, root=Path("."))
    _pos, wrapper = _figures(doc)[0]

    assert {(run.size, run.weight) for run in _runs(wrapper)} == {
        (run.size, run.weight) for run in _runs(wide_doc.root)
    }
    assert {
        path.stroke.width for path in _paths(wrapper) if path.stroke is not None
    } == {
        path.stroke.width
        for path in _paths(wide_doc.root)
        if path.stroke is not None
    }
    assert [
        (symbol.id.removeprefix("plot/"), symbol.path) for symbol in doc.symbols
    ] == [(symbol.id, symbol.path) for symbol in wide_doc.symbols]

    narrow_doc = resolve(narrow, root=Path("."))
    assert ink.panel_clip(doc).w == ink.panel_clip(narrow_doc).w
    assert ink.panel_clip(doc).w < ink.panel_clip(wide_doc).w
    assert ink.panel_clip(doc).x == 54.0 + ink.panel_clip(narrow_doc).x
    positions = {
        item.positions for item in _items(wrapper, geom.Markers)
    }
    wide_positions = {
        item.positions
        for item in _items(wide_doc.root, geom.Markers)
    }
    assert positions and positions != wide_positions


def test_child_failure_carries_row_cell_provenance_and_the_inner_stage(
    tmp_path: Path,
) -> None:
    missing = _missing_data_child("missing", 100, 80)
    page = _page([(10, [_cell(_declared_child("a", 100, 80)), _cell(missing)])])
    with pytest.raises(ResolveError) as exc_info:
        resolve(page, root=tmp_path)
    assert str(exc_info.value).startswith(
        "while resolving page child [0,1] (its plot lines up with others in its row) in figure 'missing': "
    )
    assert isinstance(exc_info.value.__cause__, ResolveError)
    assert "building tables" in str(exc_info.value.__cause__)


# fonts


def test_a_face_with_an_inverted_line_box_is_rejected(tmp_path: Path) -> None:
    # Face validation requires a positive typo ascender but not a negative
    # descender, so this face loads. Its band would be -12pt, lifting every row
    # over its predecessor and above the top margin with zero ink overflow.
    path = tmp_path / "inverted.ttf"
    path.write_bytes(
        mutate_test_font(
            build_test_font(family="Inverted Sans", ps_name="Inverted-Regular"),
            lambda font: setattr(font["OS/2"], "sTypoDescender", 2000),
        )
    )
    face = ff.font_face(path, root=tmp_path)
    page = _page(
        [
            (
                0.0,
                [
                    _cell(
                        _declared_child("a", 234.0, 120.0).clone(fonts=[face])
                    )
                ],
            )
        ],
        fonts=[face],
        letters=nodes.PanelLetters(weight=400),
    )
    with pytest.raises(ValueError) as exc_info:
        _resolve_page(page, tmp_path, None)
    assert str(exc_info.value) == (
        "the page font has an inverted line box (typo ascender 800.0, typo "
        "descender 2000.0); the panel-letter band cannot be negative"
    )


def test_two_children_with_colliding_symbol_ids_stay_distinct() -> None:
    left = _auto_child("left", 234.0, 216.0, fill="#ff0000")
    right = _auto_child("right", 234.0, 216.0, fill="#0000ff")
    left_doc = resolve(left, root=Path("."))
    right_doc = resolve(right, root=Path("."))
    raw = {symbol.id for symbol in left_doc.symbols}
    assert raw and raw == {symbol.id for symbol in right_doc.symbols}
    (raw_id,) = raw

    doc = resolve(_page([(36.0, [_cell(left), _cell(right)])]), root=Path("."))
    ids = [symbol.id for symbol in doc.symbols]
    assert len(ids) == len(set(ids)) == 2
    by_id = {symbol.id: symbol for symbol in doc.symbols}
    assert by_id[f"left/{raw_id}"].path.fill == geom.RGB(1.0, 0.0, 0.0)
    assert by_id[f"right/{raw_id}"].path.fill == geom.RGB(0.0, 0.0, 1.0)
    for (_pos, wrapper), prefix in zip(
        _figures(doc), ("left/", "right/"), strict=True
    ):
        used = {
            item.symbol_id
            for item in _items(wrapper, geom.Markers)
        }
        assert used and all(symbol_id.startswith(prefix) for symbol_id in used)
        assert all(item.keys == ("a", "b", "c", "d") for item in _items(wrapper, geom.Markers))
        assert used <= set(ids)

    svg = render_doc_svg(doc)
    for symbol_id in ids:
        assert svg.count(f'<symbol id="{symbol_id}--ff') == 1
        assert f'href="#{symbol_id}--ff' in svg


def test_a_child_whose_ink_escapes_its_own_canvas_fails_with_cell_provenance() -> None:
    over = (
        ff.Figure({"dummy": [1.0]}, id="over")
        .size(60.0, 40.0, "pt")
        .add(ff.text(content="X" * 40), x=ff.val(0.5), y=ff.val(0.5))
        .scale(
            x=ff.linear(domain=[0.0, 1.0], ticks=[], tick_labels=[]),
            y=ff.linear(domain=[0.0, 1.0], ticks=[], tick_labels=[]),
        )
        .frame(5.0, 5.0, 5.0, 5.0)
        .guide(axis="none", title="")
        .spec()
    )
    page = _page(
        [(10.0, [_cell(_declared_child("fine", 60.0, 40.0)), _cell(over)])]
    )
    with pytest.raises(ResolveError) as exc_info:
        resolve(page, root=Path("."))
    assert str(exc_info.value).startswith(
        "while resolving page child [0,1] (its plot lines up with others in its row) in figure 'over': "
    )
    inner = exc_info.value.__cause__
    assert isinstance(inner, ResolveError)
    assert "auditing page containment" in str(inner)
    assert "figure ink extends outside the physical page" in str(inner.__cause__)


def test_the_page_wide_ink_audit_catches_a_child_that_lies_about_its_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = importlib.import_module("finalfigure.resolve")
    fake = geom.Document(
        234.0,
        216.0,
        geom.Group(
            role="root",
            id="root",
            items=(
                (
                    geom.Pos(0.0, 0.0),
                    geom.Path(
                        ("M", "L"),
                        (0.0, 0.0, 900.0, 900.0),
                        stroke=geom.Stroke(geom.RGB(0.0, 0.0, 0.0), 1.0),
                    ),
                ),
            ),
        ),
    )
    monkeypatch.setattr(module, "resolve", lambda *_args, **_kwargs: fake)
    page = _page([(0.0, [_cell(_declared_child("fake", 234.0, 216.0))])])
    with pytest.raises(ValueError) as exc_info:
        _resolve_page(page, Path("."), None)
    message = str(exc_info.value)
    assert message.startswith("page ink extends outside the physical page (right=")
    assert "bottom=" in message
    assert "page_overflow" not in message
