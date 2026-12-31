"""Every character an SVG draws must have a glyph in the font that SVG embeds.

A viewer looks each character up in the embedded font. Next to capitals, Inter draws
taller brackets that the font reaches only through a table the smaller embedded copy
leaves out, so without a fix "(" had no glyph and fell back to a system font.
"""

import base64
import importlib
import io
import re

import pypdf
import pytest
from fontTools.ttLib import TTFont

import finalfigure as ff
from finalfigure import geom
from finalfigure.fonts import inter_static

fftext = importlib.import_module("finalfigure.text")  # ff.text hides the module
_FONT_SRC = re.compile(r"src:url\(data:font/woff2;base64,([A-Za-z0-9+/=]+)\)")
_DATA_TEXT = re.compile(r'data-text="([^"]*)"')


def _unescape(s: str) -> str:
    return (s.replace("&amp;", "&").replace("&lt;", "<")
             .replace("&gt;", ">").replace("&quot;", '"').replace("&#39;", "'"))


def _doc_with_text(text: str) -> geom.Document:
    shaped = fftext.shape(inter_static(400), text)
    upem = fftext.font_metrics(inter_static(400)).upem
    size = 10.67
    run = geom.GlyphRun(
        font_id="body",
        size=size,
        glyphs=tuple((gid, x / upem * size, y / upem * size)
                     for gid, x, y in shaped.glyphs),
        text=text,
        byte_ranges=shaped.byte_ranges,
        fill=geom.RGB(0.0, 0.0, 0.0),
        weight=400,
    )
    root = geom.Group(role="root", id="root",
                      items=((geom.Pos(10.0, 40.0), run),))
    return geom.Document(width_pt=400.0, height_pt=80.0, root=root)


def _coverage(svg: str) -> tuple[set[str], set[int]]:
    covered: set[int] = set()
    for b64 in _FONT_SRC.findall(svg):
        covered |= set(TTFont(io.BytesIO(base64.b64decode(b64))).getBestCmap())
    used: set[str] = set()
    for m in _DATA_TEXT.findall(svg):
        used |= set(_unescape(m))
    return used, covered


@pytest.mark.parametrize("text", [
    "Parallel ensemble F1 (%)",   # case-variant parens
    "Delta = +5 - 3",             # plus / minus / equals
    "Rate ± 2.5",
    "plain lowercase text",
])
def test_every_rendered_character_resolves_in_the_embedded_font(text: str) -> None:
    used, covered = _coverage(ff.to_svg(_doc_with_text(text)))
    missing = sorted(c for c in used if ord(c) not in covered and c != "\n")
    assert not missing, f"{text!r} renders {missing} with no embedded glyph"


@pytest.mark.parametrize(("text", "drawn"), [
    ("A -> B", "A → B"), ("→ ->", "→ →"), ("-> →", "→ →"), ("C->T", "C→T"),
    ("5'->3'", "5'→3'"), ("a <=> b", "a ⇔ b"), ("Cafe\u0301", "Café"), ("CAFE\u0301", "CAFÉ"),
])
def test_joined_characters_keep_their_text_and_draw_as_one_character(text: str, drawn: str) -> None:
    # Inter draws "->" and "→" with the same glyph. SVG drops GSUB, so it must write the
    # one character that reaches that glyph.
    doc = _doc_with_text(text)
    pdf = ff.to_pdf(doc)
    assert pypdf.PdfReader(io.BytesIO(pdf)).pages[0].extract_text() == text
    svg = ff.to_svg(doc)
    assert _unescape(_DATA_TEXT.findall(svg)[0]) == text
    spans = _unescape("".join(re.findall(r"<tspan[^>]*>([^<]*)</tspan>", svg)))
    assert spans == drawn
    assert not {ord(c) for c in spans} - _coverage(svg)[1]


def test_case_variant_is_mapped_to_the_variant_glyph_not_the_base() -> None:
    # The point is not merely that "(" resolves, but that it resolves to the
    # glyph we shaped and measured.
    doc = _doc_with_text("F1 (%)")
    svg = ff.to_svg(doc)
    b64 = _FONT_SRC.findall(svg)
    assert b64, "no embedded font"
    sub = TTFont(io.BytesIO(base64.b64decode(b64[0])))
    (_, run), = doc.root.items
    assert sub.getGlyphID(sub.getBestCmap()[ord("(")]) in {glyph[0] for glyph in run.glyphs}
