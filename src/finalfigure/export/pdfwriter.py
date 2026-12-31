"""Embed fonts in a PDF and write its text.

Fonts are cut to the glyphs used and named after them, so the same input gives the same
bytes. Characters are written as glyph numbers, with a table back to text for copying.
"""

import hashlib
import io
from dataclasses import dataclass, field
from collections.abc import Iterable, Iterator

import pydyf
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

from finalfigure.fonts import _PINNED_FONT_EPOCH
from finalfigure.geom import GlyphRun as PositionedRun
from finalfigure.geom import Image
from finalfigure.images import jpeg_is_gray, png_pixels
from finalfigure.text import GlyphRun


def subset_tag(gids: set[int]) -> str:
    """Deterministic 6-letter subset prefix from the charset (mpl recipe)."""
    digest = hashlib.md5(",".join(map(str, sorted(gids))).encode()).hexdigest()
    return "".join(chr(ord("A") + int(c, 16) % 26) for c in digest[:6])


def font_bytes_of(tt: TTFont) -> bytes:
    buf = io.BytesIO()
    tt.save(buf)
    return buf.getvalue()


def subset_font(font_bytes: bytes, gids: set[int]) -> TTFont:
    """The font with only the outlines of ``gids``, under their own numbers."""
    tt = TTFont(io.BytesIO(font_bytes), recalcTimestamp=False)
    opts = Options(
        retain_gids=True, notdef_outline=True, hinting=False, desubroutinize=True
    )
    opts.drop_tables += ["GSUB", "GPOS"]
    sub = Subsetter(opts)
    sub.populate(gids=sorted(gids | {0}))
    sub.subset(tt)
    # TTFont.save() otherwise stamps the current time.
    tt["head"].modified = _PINNED_FONT_EPOCH
    tt["head"].created = _PINNED_FONT_EPOCH
    return tt


def _name_for_editing(tt: TTFont, ps_name: str, gid_to_unicode: dict[int, str]) -> None:
    """Make the font's own name and character table agree with the PDF's.

    PDF readers use the PDF's, but Illustrator also reads the font's. When they differ it
    reports a missing font, or loses characters, once the text is made editable.
    """
    order = tt.getGlyphOrder()
    by_character: dict[int, list[int]] = {}
    for gid, text in gid_to_unicode.items():
        if len(text) == 1 and gid:
            by_character.setdefault(ord(text), []).append(gid)
    for table in tt["cmap"].tables:
        if not table.isUnicode() or table.format not in (4, 12):
            continue
        for codepoint, glyph_ids in sorted(by_character.items()):
            if len(glyph_ids) != 1 or (table.format != 12 and codepoint > 0xFFFF):
                continue
            glyph = order[glyph_ids[0]]
            table.cmap[codepoint] = glyph
            # Inter names some alternates, such as its short hyphen, only with a private code.
            for alias, name in list(table.cmap.items()):
                private = (
                    0xE000 <= alias <= 0xF8FF
                    or 0xF0000 <= alias <= 0xFFFFD
                    or 0x100000 <= alias <= 0x10FFFD
                )
                if private and alias != codepoint and name == glyph:
                    del table.cmap[alias]

    records = {(r.platformID, r.platEncID, r.langID) for r in tt["name"].names if r.nameID == 6}
    for platform, encoding, language in sorted(records) or [(3, 1, 0x409)]:
        tt["name"].setName(ps_name, 6, platform, encoding, language)
    if "CFF " in tt:
        tt["CFF "].cff.fontNames = [ps_name]


def glyph_text(run: GlyphRun | PositionedRun) -> Iterator[tuple[int, str]]:
    """Keep each occurrence since different source strings can share a glyph."""
    data = run.text.encode("utf-8")
    for (gid, _x, _y), (start, end) in zip(run.glyphs, run.byte_ranges):
        yield gid, data[start:end].decode("utf-8", "replace")


def unicode_maps(
    runs: Iterable[GlyphRun | PositionedRun],
) -> tuple[dict[int, str], tuple[tuple[int, str], ...]]:
    spellings = {pair for run in runs for pair in glyph_text(run)}
    # Prefer a single character for the embedded cmap, independent of run order.
    primary: dict[int, str] = {}
    for gid, text in sorted(spellings, key=lambda p: (len(p[1]) != 1, p)):
        primary.setdefault(gid, text)
    return primary, tuple(sorted(spellings - primary.items()))


@dataclass
class EmbeddedFont:
    """An embedded font's PDF reference, and the glyph widths (1000 to the em) that
    text positioning needs."""

    type0: pydyf.Dictionary
    widths: dict[int, int]
    aliases: dict[tuple[int, str], pydyf.Dictionary] = field(default_factory=dict)

    @property
    def reference(self) -> bytes:
        return self.type0.reference


def embed_font(pdf: pydyf.PDF, font_bytes: bytes, ps_name: str, runs: list[PositionedRun]) -> EmbeddedFont:
    """Embed the glyphs that ``runs`` use, and the text they stand for."""
    gids = {glyph[0] for run in runs for glyph in run.glyphs}
    gid_to_unicode, aliases = unicode_maps(runs)
    tt = subset_font(font_bytes, gids)
    _name_for_editing(tt, ps_name, gid_to_unicode)
    sub_bytes = font_bytes_of(tt)
    is_cff = "CFF " in tt
    base = f"{subset_tag(gids)}+{ps_name}"
    scale = 1000.0 / tt["head"].unitsPerEm

    head, hhea, os2 = tt["head"], tt["hhea"], tt["OS/2"]
    hmtx = tt["hmtx"]
    order = tt.getGlyphOrder()
    widths: dict[int, int] = {}
    for gid in sorted(gids | {0}):
        if gid < len(order) and order[gid] in hmtx.metrics:
            widths[gid] = round(hmtx.metrics[order[gid]][0] * scale)

    if is_cff:
        file_key, file_extra = "FontFile3", {"Subtype": "/OpenType"}
        descendant_subtype = "/CIDFontType0"
    else:
        file_key, file_extra = "FontFile2", {}
        descendant_subtype = "/CIDFontType2"

    font_file = pydyf.Stream(
        [sub_bytes],
        extra=pydyf.Dictionary({"Length1": len(sub_bytes), **file_extra}),
        compress=True,
    )
    pdf.add_object(font_file)

    descriptor = pydyf.Dictionary({
        "Type": "/FontDescriptor",
        "FontName": f"/{base}",
        "Flags": 32,
        "FontBBox": pydyf.Array([
            round(head.xMin * scale), round(head.yMin * scale),
            round(head.xMax * scale), round(head.yMax * scale),
        ]),
        "ItalicAngle": 0,
        "Ascent": round(hhea.ascent * scale),
        "Descent": round(hhea.descent * scale),
        "CapHeight": round((getattr(os2, "sCapHeight", 0) or hhea.ascent) * scale),
        "StemV": 80,
        file_key: font_file.reference,
    })
    pdf.add_object(descriptor)

    w_array = pydyf.Array()
    for gid in sorted(widths):
        w_array.append(gid)
        w_array.append(pydyf.Array([widths[gid]]))

    cid_font = pydyf.Dictionary({
        "Type": "/Font",
        "Subtype": descendant_subtype,
        "BaseFont": f"/{base}",
        "CIDSystemInfo": pydyf.Dictionary({
            "Registry": pydyf.String("Adobe"),
            "Ordering": pydyf.String("Identity"),
            "Supplement": 0,
        }),
        "W": w_array,
        "FontDescriptor": descriptor.reference,
    })
    if not is_cff:
        cid_font["CIDToGIDMap"] = "/Identity"
    pdf.add_object(cid_font)

    type0 = _type0(pdf, base, cid_font, gid_to_unicode)
    font = EmbeddedFont(type0, widths)
    # Share the outlines and widths, varying only the ToUnicode map.
    for gid, text in aliases:
        font.aliases[gid, text] = _type0(pdf, base, cid_font, {gid: text})
    return font


def embed_image(pdf: pydyf.PDF, image: Image) -> bytes:
    """Embed the picture's own compressed pixels, with its opacity apart if it has any."""
    def add(data: bytes, space: object, depth: int, *, compress: bool = False, **extra: object) -> bytes:
        stream = pydyf.Stream([data], compress=compress, extra=pydyf.Dictionary({
            "Type": "/XObject", "Subtype": "/Image", "Width": image.cols, "Height": image.rows,
            "ColorSpace": space, "BitsPerComponent": depth, **extra}))
        pdf.add_object(stream)
        return stream.reference

    if image.format == "jpeg":
        return add(image.data, "/DeviceGray" if jpeg_is_gray(image) else "/DeviceRGB", 8, Filter="/DCTDecode")
    pixels = png_pixels(image)
    extra: dict[str, object] = {}
    if pixels.packed:
        extra = {"Filter": "/FlateDecode", "DecodeParms": pydyf.Dictionary({
            "Predictor": 15, "Colors": pixels.channels, "BitsPerComponent": pixels.depth, "Columns": image.cols})}
    if pixels.alpha:
        extra["SMask"] = add(pixels.alpha, "/DeviceGray", pixels.depth, compress=True)
    if pixels.clear:
        extra["Mask"] = pydyf.Array([bound for value in pixels.clear for bound in (value, value)])
    space: object = "/DeviceRGB" if pixels.channels == 3 else "/DeviceGray"
    if pixels.palette:
        space = pydyf.Array(["/Indexed", "/DeviceRGB", len(pixels.palette) // 3 - 1, f"<{pixels.palette.hex()}>"])
    return add(pixels.data, space, pixels.depth, compress=not pixels.packed, **extra)


def _type0(pdf: pydyf.PDF, base: str, cid_font: pydyf.Dictionary,
           gid_to_unicode: dict[int, str]) -> pydyf.Dictionary:
    bfchars = []
    for gid, uni in sorted(gid_to_unicode.items()):
        hexu = "".join(f"{b:02X}" for b in uni.encode("utf-16-be"))
        bfchars.append(f"<{gid:04X}> <{hexu}>")
    cmap = "\n".join([
        "/CIDInit /ProcSet findresource begin",
        "12 dict begin",
        "begincmap",
        "/CIDSystemInfo <</Registry (Adobe) /Ordering (UCS) /Supplement 0>> def",
        "/CMapName /Adobe-Identity-UCS def",
        "/CMapType 2 def",
        "1 begincodespacerange",
        "<0000> <FFFF>",
        "endcodespacerange",
        f"{len(bfchars)} beginbfchar",
        *bfchars,
        "endbfchar",
        "endcmap",
        "CMapName currentdict /CMap defineresource pop",
        "end",
        "end",
    ]).encode()
    to_unicode = pydyf.Stream([cmap], compress=True)
    pdf.add_object(to_unicode)

    type0 = pydyf.Dictionary({
        "Type": "/Font",
        "Subtype": "/Type0",
        "BaseFont": f"/{base}",
        "Encoding": "/Identity-H",
        "DescendantFonts": pydyf.Array([cid_font.reference]),
        "ToUnicode": to_unicode.reference,
    })
    pdf.add_object(type0)
    return type0


def tj_array_from_positions(
    glyphs: tuple[tuple[int, float, float], ...],
    size_pt: float,
    widths: dict[int, int],
    font_keys: tuple[str, ...] = (),
) -> str:
    """The PDF text arrays that put each glyph at its place, in points from the start of the
    run. A viewer moves on by the glyph's own width, so each entry is the difference, in
    thousandths of the type size. An accent above a letter also needs the text raised.
    """
    body: list[str] = []
    pen_pt = height = 0.0
    for i, (gid, gx, gy) in enumerate(glyphs):
        if font_keys and i and font_keys[i] != font_keys[i - 1]:
            body.append(f"] TJ /{font_keys[i]} {size_pt:f} Tf [")
        if gy != height:
            body.append(f"] TJ {-gy:f} Ts [")
            height = gy
        delta = (pen_pt - gx) / size_pt * 1000.0
        if abs(delta) > 0.01:
            body.append(f"{delta:.1f}")
        body.append(f"<{gid:04x}>")
        w = widths.get(gid, 0)
        pen_pt = gx + w / 1000.0 * size_pt
    # The height would otherwise stay for the text after this.
    return f"[{' '.join(body)}] TJ" + (" 0 Ts" if height else "")
