"""Reading an exported SVG back, and assembling finished panels into a plate."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from _registry import FIXTURES, build_doc

import finalfigure as ff
from finalfigure.drawing import _join_accents
from finalfigure.fonts import inter_static
from finalfigure.geom import Document, GlyphRun, Group, Path as Shape, Pos, _placed_items


def _without_fonts(svg: str) -> str:
    # The reader gives all text one font id, so the embedded subsets can differ.
    return re.sub(r"<style>.*?</style>", "", svg)


# Embedding fonts makes each figure slow, so every ninth one stands for the rest.
@pytest.mark.parametrize("fig_id", list(FIXTURES)[::9])
def test_a_drawing_read_back_exports_the_same_svg(fig_id: str, tmp_path: Path) -> None:
    svg = ff.to_svg(build_doc(fig_id))
    path = tmp_path / "drawing.svg"
    path.write_text(svg)
    assert _without_fonts(ff.to_svg(ff.read_svg(path))) == _without_fonts(svg)


def _titled(title: str, fill: str = "#ff0000") -> str:
    return (ff.Figure({"x": [1.0, 2.0], "y": [1.0, 2.0]}, id="t").add(ff.point(fill=fill), x="x", y="y")
            .guide(axis="x", title=title).to_svg())


@pytest.mark.parametrize("title", ["5'->3' C->T", "Cafe\u0301 a<=>b", "X\u0304 and p\u0302"])
def test_joined_characters_read_back(title: str, tmp_path: Path) -> None:
    path = tmp_path / "drawing.svg"
    path.write_text(_titled(title))
    assert _without_fonts(ff.to_svg(ff.read_svg(path))) == _without_fonts(path.read_text())


def test_an_older_file_with_its_accents_in_place_reads_back(tmp_path: Path) -> None:
    title = "X\u0304 and p\u0302"
    path = tmp_path / "older.svg"
    path.write_text(_join_accents(_titled(title)))
    assert "data-accent" not in path.read_text()
    assert _without_fonts(ff.to_svg(ff.read_svg(path))) == _without_fonts(_titled(title))


def test_panels_with_similar_names_keep_their_colors(tmp_path: Path) -> None:
    red, blue = (ff.Figure({"x": [1.0], "y": [1.0]}, id=name).size(3, 2).add(ff.point(fill=fill), x="x", y="y")
                 for name, fill in (("A%20B", "#ff0000"), ("A_20B", "#0000ff")))
    path = tmp_path / "drawing.svg"
    ff.compose([[red, blue]]).savefig(path)
    svg = path.read_text()
    assert "rgb(255,0,0)" in svg and "rgb(0,0,255)" in svg
    assert _without_fonts(ff.to_svg(ff.read_svg(path))) == _without_fonts(svg)


def test_figures_on_one_page_never_share_a_marker_name(tmp_path: Path) -> None:
    red, blue = (_titled("Dose", fill) for fill in ("#ff0000", "#0000ff"))
    names = [set(re.findall(r'<symbol id="([^"]+)"', svg)) for svg in (red, blue)]
    assert all(names) and not names[0] & names[1]
    # A file written before the names carried a digest still reads.
    path = tmp_path / "older.svg"
    path.write_text(re.sub(r"--ff[0-9a-f]{8}", "", red))
    assert _without_fonts(ff.to_svg(ff.read_svg(path))) == _without_fonts(red)


def test_pdf_cuts_corners_where_svg_does() -> None:
    assert b"\n4 M\n" in ff.to_pdf(_panel(50, 50))


def test_a_drawing_read_back_exports_as_pdf(tmp_path: Path) -> None:
    path = ff.savefig(build_doc("precision-recall"), tmp_path / "drawing.svg")
    assert ff.to_pdf(ff.read_svg(path)).startswith(b"%PDF")


def test_an_svg_with_something_added_is_refused(tmp_path: Path) -> None:
    svg = ff.to_svg(_panel(50, 50))
    path = tmp_path / "edited.svg"
    for extra in ('<path d="M0 0 H5" fill="none"/>', '<rect width="5" height="5"/>'):
        path.write_text(svg.replace("</svg>", extra + "</svg>"))
        with pytest.raises(ValueError, match="was not exported by finalfigure as it stands"):
            ff.read_svg(path)


def test_text_in_another_font_called_inter_is_refused(tmp_path: Path) -> None:
    (tmp_path / "bold.ttf").write_bytes(inter_static(700))
    figure = ff.Figure({"x": [1, 2], "y": [1, 2]}).add(ff.point(), x="x", y="y")
    figure = figure.font(ff.font_face("bold.ttf", root=tmp_path, family="Inter", weight=400))
    path = figure.savefig(tmp_path / "drawing.svg", root=tmp_path)
    with pytest.raises(ValueError, match="not the packaged Inter"):
        ff.read_svg(path)


def _panel(width: float, height: float) -> Document:
    return Document(width, height, Group("root", "panel"))


def _places(plate: Document) -> tuple[dict[str, Pos], dict[str, Pos]]:
    def placed(prefix: str) -> dict[str, Pos]:
        return {item.id.removeprefix(prefix): pos for pos, item in plate.root.items if item.id.startswith(prefix)}

    return placed("fig/"), placed("panel-label/")


def test_a_plate_places_panels_stacks_and_letters() -> None:
    plate = ff.plate(
        [
            ff.PlateRow([_panel(80, 100), [_panel(60, 40), _panel(60, 50)]], gap=6, stack_gap=4),
            ff.PlateRow([_panel(100, 30)], align="center"),
            ff.PlateRow([_panel(190, 20)], letters="above", align="center"),
        ],
        width=200, row_gap=8, letter_size=10, letter_space=10, letter_baseline=9,
    )
    panels, letters = _places(plate)
    assert panels == {
        "a": Pos(10, 0), "b": Pos(106, 0), "c": Pos(106, 44),
        "d": Pos(55, 108), "e": Pos(5, 156),
    }
    # A centered panel's letter stays at the left edge.
    assert letters == {"a": Pos(0, 9), "b": Pos(96, 9), "c": Pos(96, 53), "d": Pos(0, 117), "e": Pos(0, 155)}
    assert (plate.width_pt, plate.height_pt) == (200, 176)


def test_a_plate_keeps_every_type_size() -> None:
    drawings = [build_doc(i) for i in ("precision-recall", "arc-pie")]
    plate = ff.plate([ff.PlateRow([d]) for d in drawings], width=700, letter_size=14)

    def sizes(doc: Document) -> set[float]:
        return {item.size for item, *_ in _placed_items(doc.root) if isinstance(item, GlyphRun)}

    assert sizes(plate) == sizes(drawings[0]) | sizes(drawings[1]) | {14}
    assert ff.to_pdf(plate).startswith(b"%PDF")


def test_a_plate_refuses_panels_that_do_not_fit() -> None:
    with pytest.raises(ValueError, match="row 1 needs 224 of width"):
        ff.plate([ff.PlateRow([_panel(98, 10), _panel(98, 10)])], width=200)
    with pytest.raises(ValueError, match="need 60 of height"):
        ff.plate([ff.PlateRow([_panel(98, 60)])], width=200, height=50)


def test_a_drawing_printed_smaller_is_read_at_its_printed_size(tmp_path: Path) -> None:
    doc = build_doc("precision-recall")
    path = tmp_path / "drawing.svg"
    path.write_text(ff.to_svg(doc, width_pt=doc.width_pt / 2))
    read = ff.read_svg(path)
    assert (read.width_pt, read.height_pt) == pytest.approx((doc.width_pt / 2, doc.height_pt / 2), abs=1e-3)
    sizes = sorted({item.size for item, *_ in _placed_items(doc.root) if isinstance(item, GlyphRun)})
    ff.check(read, type_sizes=[size / 2 for size in sizes])
    with pytest.raises(ValueError, match="type size"):
        ff.check(read, type_sizes=sizes)


@pytest.mark.parametrize(("old", "new"), [
    ("<path ", '<path transform="translate(50,0)" '), ("<path ", '<path opacity="0.5" '),
    ("<g ", '<g style="display:none" '),
])
def test_an_edit_the_reader_would_lose_is_refused(old: str, new: str, tmp_path: Path) -> None:
    path = tmp_path / "edited.svg"
    path.write_text(ff.to_svg(build_doc("precision-recall")).replace(old, new, 1))
    with pytest.raises(ValueError, match="lose or change"):
        ff.read_svg(path)


def test_an_svg_whose_page_or_fonts_were_edited_is_refused(tmp_path: Path) -> None:
    svg = ff.to_svg(ff.Figure({"x": [0.0, 1.0], "y": [0.0, 1.0]}).add(ff.point(), x="x", y="y"))
    path = tmp_path / "edited.svg"
    path.write_text(svg)
    ff.read_svg(path)
    for old, new in (
        ("<svg ", '<svg opacity="0" '),
        ('width="468pt"', 'width="468"'),
        ('viewBox="0 0', 'viewBox="5 0'),
        ("<style>", "<style>path{opacity:0}"),
        ("<style>", "<style>path{opacity:0}</style><style>"),
    ):
        assert old in svg
        path.write_text(svg.replace(old, new, 1))
        with pytest.raises(ValueError, match="was not exported by finalfigure as it stands"):
            ff.read_svg(path)


@pytest.mark.parametrize(
    ("style", "problem"),
    [
        ({"letter_baseline": 250}, "letter 'a' runs off the page"),
        ({"letter_baseline": -3}, "letter 'a' runs off the page"),
        ({"letter_size": 0}, "letter_size must be a positive number"),
        ({"letter_space": -1}, "letter_space must be zero or more"),
    ],
)
def test_a_plate_refuses_letters_that_would_be_cut_off(style: dict[str, float], problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        ff.plate([ff.PlateRow([_panel(50, 50)])], width=100, **style)


def test_every_default_letter_fits_in_the_top_left_corner() -> None:
    for count in range(1, 27):
        ff.plate([ff.PlateRow([_panel(10, 20)] * count)], width=700)
        ff.plate([ff.PlateRow([_panel(10, 20)])] * count, width=700)


def test_saved_geometry_is_rounded_and_has_no_negative_zero() -> None:
    path = Shape(verbs=("M",), points=(1.23456789, -0.0))
    saved = Document(1.0, 1.0, Group("root", "r", items=((Pos(0, 0), path),))).to_json()
    assert repr(saved["root"]["items"][0]["item"]["points"]) == "[1.235, 0.0]"  # repr, because -0.0 == 0.0
