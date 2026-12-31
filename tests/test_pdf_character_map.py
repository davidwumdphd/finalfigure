"""Editable PDF imports must recover source characters from embedded fonts."""

from __future__ import annotations

import io
import re

from fontTools.ttLib import TTFont
import pypdf
import pytest

from _fontfactory import build_test_font, mutate_test_font
import finalfigure as ff
from finalfigure.export.pdfwriter import _name_for_editing, font_bytes_of, subset_font
from finalfigure.fonts import inter_static
from finalfigure.text import shape


def test_negative_tick_embedded_cmap_agrees_with_pdf_unicode() -> None:
    plot = (
        ff.Figure({"name": ["model-a", "model-b"], "x": [-1, 1], "y": [1, 2]})
        .add(ff.point(), key="name", x="x", y="y")
        .annotate(ff.direct_labels(id="names", text="name"))
    )
    pdf = plot.to_pdf()
    reader = pypdf.PdfReader(io.BytesIO(pdf))
    assert "-1" in reader.pages[0].extract_text()
    checked = 0
    for resource in reader.pages[0]["/Resources"]["/Font"].values():
        font = resource.get_object()
        descriptor = font["/DescendantFonts"][0]["/FontDescriptor"]
        embedded = TTFont(io.BytesIO(descriptor["/FontFile2"].get_data()))
        pairs = re.findall(
            r"<([0-9A-F]{4})> <([0-9A-F]+)>",
            font["/ToUnicode"].get_data().decode(),
        )
        for gid_hex, unicode_hex in pairs:
            if unicode_hex != "002D":
                continue
            gid = int(gid_hex, 16)
            for table in embedded["cmap"].tables:
                if table.isUnicode() and table.format in (4, 12):
                    assert embedded.getGlyphID(table.cmap[0x2D]) == gid
                    assert 0xE088 not in table.cmap
            checked += 1
    # Both the contextual negative tick and ordinary model-label hyphens.
    assert checked == 2
    assert plot.to_pdf() == pdf


def test_character_repair_preserves_glyph_ids_outlines_and_metrics() -> None:
    original = inter_static()
    run = shape(original, "-1")
    gids = {item[0] for item in run.glyphs}
    font = subset_font(original, gids)
    before = TTFont(io.BytesIO(font_bytes_of(font)))
    mapping = {run.glyphs[0][0]: "-", run.glyphs[1][0]: "1"}
    assert 0xE088 in before.getBestCmap()  # This exercises the actual defect.
    _name_for_editing(font, "Inter-Regular", mapping)
    after = TTFont(io.BytesIO(font_bytes_of(font)))
    for table in ("glyf", "loca", "hmtx", "hhea", "maxp"):
        assert after.getTableData(table) == before.getTableData(table)
    for gid, text in mapping.items():
        assert after.getGlyphID(after.getBestCmap()[ord(text)]) == gid
    assert after["head"].modified == before["head"].modified


@pytest.mark.parametrize("text", ["ordinary", "fi", "\ue088"])
def test_already_correct_or_ligature_mappings_keep_original_subset(text: str) -> None:
    original = inter_static()
    run = shape(original, text)
    gids = {item[0] for item in run.glyphs}
    font = subset_font(original, gids)
    raw = font_bytes_of(font)
    data = text.encode()
    mapping = {
        glyph[0]: data[start:end].decode()
        for glyph, (start, end) in zip(run.glyphs, run.byte_ranges)
    }
    _name_for_editing(font, "Inter-Regular", mapping)
    assert font_bytes_of(font) == raw


def test_two_variants_of_one_character_do_not_overwrite_each_other() -> None:
    original = inter_static()
    font = TTFont(io.BytesIO(original))
    standard = font.getGlyphID(font.getBestCmap()[ord("-")])
    alternate = font.getGlyphID(font.getBestCmap()[0xE088])
    subset = subset_font(original, {standard, alternate})
    raw = font_bytes_of(subset)
    _name_for_editing(subset, "Inter-Regular", {standard: "-", alternate: "-"})
    assert font_bytes_of(subset) == raw


@pytest.mark.parametrize("cff", [False, True])
def test_private_alias_repair_supports_both_outline_formats(cff: bool) -> None:
    def use_private_alias(font: TTFont) -> None:
        for table in font["cmap"].tables:
            if table.isUnicode() and 0x2D in table.cmap:
                table.cmap[0xE000] = table.cmap.pop(0x2D)

    original = mutate_test_font(build_test_font(cff=cff), use_private_alias)
    source = TTFont(io.BytesIO(original))
    gid = source.getGlyphID(source.getBestCmap()[0xE000])
    font = subset_font(original, {gid})
    before = TTFont(io.BytesIO(font_bytes_of(font)))
    _name_for_editing(font, "TestSans-Regular", {gid: "-"})
    after = TTFont(io.BytesIO(font_bytes_of(font)))
    assert after.getGlyphID(after.getBestCmap()[0x2D]) == gid
    assert 0xE000 not in after.getBestCmap()
    outline = "CFF " if cff else "glyf"
    assert after.getTableData(outline) == before.getTableData(outline)
