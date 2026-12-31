"""Deterministic generated fonts for custom-face contract tests."""

from __future__ import annotations

import io

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

PINNED_FONT_EPOCH = 3660681600


def _tt_glyph(rect: tuple[int, int, int, int] | None = None):
    pen = TTGlyphPen(None)
    if rect is not None:
        x0, y0, x1, y1 = rect
        pen.moveTo((x0, y0))
        pen.lineTo((x1, y0))
        pen.lineTo((x1, y1))
        pen.lineTo((x0, y1))
        pen.closePath()
    return pen.glyph()


def _cff_glyph(width: int, rect: tuple[int, int, int, int] | None = None):
    pen = T2CharStringPen(width, None)
    if rect is not None:
        x0, y0, x1, y1 = rect
        pen.moveTo((x0, y0))
        pen.lineTo((x1, y0))
        pen.lineTo((x1, y1))
        pen.lineTo((x0, y1))
        pen.closePath()
    return pen.getCharString(private=None, globalSubrs=[])


def build_test_font(
    *,
    family: str = "Test Sans",
    weight: int = 400,
    width: int = 600,
    cff: bool = False,
    ligature: bool = False,
    positioning: bool = False,
    hebrew: bool = False,
    ps_name: str | None = "TestSans-Regular",
) -> bytes:
    """Build one small static face without committing a binary test asset."""
    special_names = {48: "zero", 65: "A", 102: "f", 105: "i"}
    cmap = {32: "space"}
    for codepoint in range(33, 127):
        cmap[codepoint] = special_names.get(
            codepoint, f"uni{codepoint:04X}"
        )
    order = [".notdef", "space", *(cmap[cp] for cp in range(33, 127)), "fi"]
    if hebrew:
        order.append("alef")
        cmap[0x05D0] = "alef"

    builder = FontBuilder(1000, isTTF=not cff)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap(cmap)
    metrics = {glyph: (width, 0) for glyph in order}
    if cff:
        outlines = {
            glyph: _cff_glyph(
                width,
                None if glyph == "space" else (40, 0, width - 40, 700),
            )
            for glyph in order
        }
    else:
        outlines = {
            glyph: _tt_glyph(
                None if glyph == "space" else (40, 0, width - 40, 700)
            )
            for glyph in order
        }
        builder.setupGlyf(outlines)
    builder.setupHorizontalMetrics(metrics)
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupOS2(
        version=4,
        sTypoAscender=800,
        sTypoDescender=-200,
        sTypoLineGap=0,
        usWinAscent=800,
        usWinDescent=200,
        sxHeight=500,
        sCapHeight=700,
        usWeightClass=weight,
    )
    resolved_ps_name = ps_name or "TemporaryPSName"
    builder.setupNameTable(
        {
            "familyName": family,
            "typographicFamily": family,
            "styleName": "Regular" if weight == 400 else f"Weight {weight}",
            "fullName": f"{family} {weight}",
            "psName": resolved_ps_name,
            "uniqueFontIdentifier": resolved_ps_name,
        }
    )
    builder.setupPost()
    if cff:
        builder.setupCFF(
            resolved_ps_name,
            {
                "FullName": f"{family} {weight}",
                "FamilyName": family,
                "Weight": str(weight),
            },
            outlines,
            {},
        )
    builder.setupMaxp()
    builder.setupHead(created=PINNED_FONT_EPOCH, modified=PINNED_FONT_EPOCH)
    features = ""
    if ligature:
        features += "feature liga { sub f i by fi; } liga;\n"
    if positioning:
        features += "feature kern { pos A zero -80; } kern;\n"
    if features:
        addOpenTypeFeaturesFromString(
            builder.font,
            features,
        )
    if ps_name is None:
        builder.font["name"].names = [
            record
            for record in builder.font["name"].names
            if record.nameID != 6
        ]
    output = io.BytesIO()
    builder.font.save(output, reorderTables=True)
    return output.getvalue()


def mutate_test_font(raw_bytes: bytes, mutation) -> bytes:
    """Apply one table-level mutation and deterministically reserialize it."""
    font = TTFont(io.BytesIO(raw_bytes), recalcTimestamp=False)
    mutation(font)
    font.recalcBBoxes = False
    if "head" in font:
        font["head"].created = PINNED_FONT_EPOCH
        font["head"].modified = PINNED_FONT_EPOCH
    output = io.BytesIO()
    font.save(output, reorderTables=True)
    return output.getvalue()
