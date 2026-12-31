"""Building, exporting and saving a composed grid."""

from __future__ import annotations

import io
import re
from pathlib import Path

import pytest
from fontTools.ttLib import TTFont
from pypdf import PdfReader

import finalfigure as ff
from _fontfactory import build_test_font
from _marks_cases import _declared_child
from finalfigure.spec.builder import load_spec


def _text_child(
    root: Path,
    *,
    child_id: str,
    family: str,
    width: int,
) -> ff.FigureBuilder:
    font_path = root / f"{child_id}.ttf"
    font_path.write_bytes(
        build_test_font(
            family=family,
            ps_name=f"{family.replace(' ', '')}-Regular",
            width=width,
        )
    )
    return (
        ff.Figure({"dummy": [1]}, id=child_id)
        .font(ff.font_face(font_path, root=root))
        .size(80.0, 50.0, "pt")
        .add(ff.text(content="A0"), x=ff.val(0.5), y=ff.val(0.5))
        .scale(
            x=ff.linear(domain=[0.0, 1.0], ticks=[], tick_labels=[]),
            y=ff.linear(domain=[0.0, 1.0], ticks=[], tick_labels=[]),
        )
        .frame(5.0, 5.0, 5.0, 5.0)
        .guide(axis="none", title="")
    )


def _pdf_font_identities(pdf: bytes) -> list[tuple[str, set[str]]]:
    reader = PdfReader(io.BytesIO(pdf))
    resources = reader.pages[0]["/Resources"]["/Font"]
    identities = []
    for reference in resources.values():
        font = reference.get_object()
        base_font = str(font["/BaseFont"])[1:].split("+", 1)[1]
        descendant = font["/DescendantFonts"][0].get_object()
        descriptor = descendant["/FontDescriptor"].get_object()
        font_file = descriptor.get("/FontFile2") or descriptor.get("/FontFile3")
        embedded = TTFont(io.BytesIO(font_file.get_object().get_data()))
        internal_names = {
            record.toUnicode()
            for record in embedded["name"].names
            if record.nameID == 6
        }
        identities.append((base_font, internal_names))
    return identities


def test_compose_rejects_nested_composites_and_duplicate_ids() -> None:
    child = _declared_child("same", 80, 50)
    nested = ff.compose([[child]])
    with pytest.raises(TypeError, match="cannot be a nested composite"):
        ff.compose([[nested]])  # type: ignore[list-item]
    with pytest.raises(ff.SpecValueError, match="duplicate child id 'same'"):
        ff.compose([[child, child]])


def test_compose_builder_terminals_and_kind_dispatch_round_trip(
    tmp_path: Path,
) -> None:
    grid = ff.compose(
        [[_declared_child("left", 80, 50), _declared_child("right", 90, 50)]],
        id="terminal-grid",
        gutter=4.0,
        labels="1",
        label_size=8.0,
        label_weight=500,
    ).theme("default")
    before = grid.to_json()

    doc = grid.resolve()
    svg = grid.to_svg()
    pdf = grid.to_pdf()
    png = grid.to_png()
    html = grid.to_html()
    assert doc.width_pt == 174.0
    assert svg.startswith("<svg ")
    assert pdf.startswith(b"%PDF-")
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert svg in html
    assert grid.to_json() == before

    saved = grid.save_spec(tmp_path / "specs")
    loaded = load_spec(saved)
    assert isinstance(loaded, ff.ComposeBuilder)
    assert loaded.to_json() == before
    assert loaded.to_svg() == svg
    assert ff.ComposeBuilder.load(saved).to_pdf() == pdf
    with pytest.raises(TypeError, match="holds a composite, not a figure"):
        ff.FigureBuilder.load(saved)

    for suffix, expected in (
        (".svg", svg.encode()),
        (".pdf", pdf),
        (".png", png),
        (".html", html.encode()),
    ):
        output = tmp_path / f"terminal{suffix}"
        assert grid.savefig(output) == output
        assert output.read_bytes() == expected


def test_composite_aliases_case_insensitive_font_collisions(tmp_path: Path) -> None:
    grid = ff.compose(
        [[
            _text_child(tmp_path, child_id="narrow", family="Shared Sans", width=500),
            _text_child(tmp_path, child_id="wide", family="shared sans", width=700),
        ]],
        gutter=0.0,
        labels="A",
        label_size=9.0,
        label_weight=600,
    )

    svg = grid.to_svg(root=tmp_path)
    assert svg.count("@font-face{") == 3
    assert 'font-family:"FinalFigureComposite0"' in svg
    assert 'font-family:"FinalFigureComposite1"' in svg
    assert 'font-family:"Inter"' in svg
    assert 'font-family="FinalFigureComposite0"' in svg
    assert 'font-family="FinalFigureComposite1"' in svg
    assert grid.to_svg(root=tmp_path) == svg
    assert grid.to_png(root=tmp_path) == grid.to_png(root=tmp_path)
    pdf = grid.to_pdf(root=tmp_path)
    assert pdf == grid.to_pdf(root=tmp_path)
    identities = _pdf_font_identities(pdf)
    assert any(name.startswith("FinalFigureComposite0-") for name, _ in identities)
    assert any(name.startswith("FinalFigureComposite1-") for name, _ in identities)
    assert all(internal == {name} for name, internal in identities)
    assert svg in grid.to_html(root=tmp_path)


def test_a_cropped_plot_is_cut_in_its_own_place_in_the_pdf() -> None:
    axis = ff.linear(domain=[0, 1], ticks=[0, 1], tick_labels=["0", "1"])

    def panel(name: str) -> ff.FigureBuilder:
        return ff.Figure({"x": [0.5, 3.0], "y": [0.5, 3.0]}, id=name).size(3, 2).add(
            ff.line(), x="x", y="y").scale(x=axis, y=axis).frame(40, 20, 10, 40)

    pdf = ff.to_pdf(ff.compose([[panel("a"), panel("b")]], gutter=0))
    stream = PdfReader(io.BytesIO(pdf)).pages[0].get_contents().get_data().decode("latin-1")
    cuts = {tuple(map(float, cut)) for cut in re.findall(r"(\S+) (\S+) (\S+) (\S+) re\s+W\s+n", stream)}
    assert {(40, 10, 156, 94), (256, 10, 156, 94)} <= cuts
