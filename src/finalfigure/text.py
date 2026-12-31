"""Text shaping and measurement, in font units and cached."""

import io
from dataclasses import dataclass
from functools import lru_cache

import uharfbuzz as hb
from fontTools.pens.basePen import BasePen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont


@dataclass(frozen=True)
class GlyphRun:
    """Shaped text in font units: multiply by size / upem.

    glyphs: (glyph id, x, y) where each is drawn. advances: how far each moves the pen.
    byte_ranges: the UTF-8 bytes of ``text`` that each glyph stands for.
    """

    glyphs: tuple[tuple[int, float, float], ...]
    advances: tuple[float, ...]
    advance: float
    upem: int
    text: str
    byte_ranges: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class FontMetrics:
    upem: int
    typo_ascender: float
    typo_descender: float
    typo_line_gap: float


@dataclass(frozen=True)
class Box:
    """A measurement box in font units. y-down convention is applied by callers;
    these are raw glyph-space extents (y-up font space)."""

    x0: float
    y0: float
    x1: float
    y1: float


@lru_cache(maxsize=64)
def _hb_font(font_bytes: bytes) -> tuple[hb.Font, int]:
    face = hb.Face(font_bytes)
    return hb.Font(face), face.upem


@lru_cache(maxsize=64)
def _tt_font(font_bytes: bytes) -> TTFont:
    return TTFont(io.BytesIO(font_bytes))


def font_metrics(font_bytes: bytes) -> FontMetrics:
    """OS/2 typo metrics for line stacking."""
    tt = _tt_font(font_bytes)
    os2 = tt["OS/2"]
    return FontMetrics(
        upem=tt["head"].unitsPerEm,
        typo_ascender=float(os2.sTypoAscender),
        typo_descender=float(os2.sTypoDescender),
        typo_line_gap=float(os2.sTypoLineGap),
    )


def line_height(font_bytes: bytes, size_pt: float) -> float:
    """The font's own distance between lines, in points."""
    m = font_metrics(font_bytes)
    return (m.typo_ascender - m.typo_descender + m.typo_line_gap) / m.upem * size_pt


def _char_byte_offsets(text: str) -> list[int]:
    """Byte offset of each character start in text.encode('utf-8'), plus the
    total length as a final sentinel. Index by character cluster."""
    offsets = [0]
    acc = 0
    for ch in text:
        acc += len(ch.encode("utf-8"))
        offsets.append(acc)
    return offsets


def _byte_ranges(clusters: list[int], n_glyphs: int, text: str) -> tuple[tuple[int, int], ...]:
    """The UTF-8 bytes each glyph stands for. A glyph runs up to the next one's start."""
    char_to_byte = _char_byte_offsets(text)
    n_chars = len(text)
    ranges: list[tuple[int, int]] = []
    for i in range(n_glyphs):
        c_start = clusters[i]
        c_end = n_chars
        for j in range(i + 1, n_glyphs):
            if clusters[j] != c_start:
                c_end = clusters[j]
                break
        if c_end < c_start:
            c_end = c_start
        ranges.append((char_to_byte[c_start], char_to_byte[c_end]))
    return tuple(ranges)


@lru_cache(maxsize=256)
def _shape_cached(
    font_bytes: bytes, text: str, features: tuple[tuple[str, bool], ...]
) -> GlyphRun:
    font, upem = _hb_font(font_bytes)
    buf = hb.Buffer()
    # Separately drawn combining marks must not repeat the entire base cluster
    # in SVG text and PDF ToUnicode.
    buf.cluster_level = hb.BufferClusterLevel.MONOTONE_CHARACTERS
    buf.add_str(text)
    buf.guess_segment_properties()
    # Script still derives from the text, preserving Greek and scientific
    # symbols. Direction and language are fixed so shaping cannot vary with
    # process locale, and the engine's monotonic-LTR byte-range model remains
    # an explicit contract rather than an accidental HarfBuzz default.
    buf.direction = "ltr"
    buf.language = "en"
    hb.shape(font, buf, dict(features))

    infos = buf.glyph_infos
    pos = buf.glyph_positions or ()  # HarfBuzz returns None for an empty run.
    glyphs: list[tuple[int, float, float]] = []
    advances: list[float] = []
    pen_x = 0.0
    clusters: list[int] = []
    for gi, gp in zip(infos, pos, strict=True):
        glyphs.append((gi.codepoint, pen_x + gp.x_offset, gp.y_offset))
        advances.append(float(gp.x_advance))
        pen_x += gp.x_advance
        clusters.append(gi.cluster)

    ranges = _byte_ranges(clusters, len(glyphs), text)
    return GlyphRun(
        glyphs=tuple(glyphs),
        advances=tuple(advances),
        advance=pen_x,
        upem=upem,
        text=text,
        byte_ranges=ranges,
    )


def shape(
    font_bytes: bytes,
    text: str,
    features: dict[str, bool] | None = None,
) -> GlyphRun:
    """Shape text into a GlyphRun in font units. Pure, cached on
    (font, features, text). x_offset is folded into glyph x positions; the run
    advance accumulates x_advance only (offsets are transient pen nudges)."""
    feats = features if features is not None else {"kern": True, "liga": True}
    return _shape_cached(font_bytes, text, tuple(sorted(feats.items())))


def measure_pt(font_bytes: bytes, text: str, size_pt: float) -> float:
    """Shaped advance width of text in pt."""
    run = shape(font_bytes, text)
    return run.advance / run.upem * size_pt


@lru_cache(maxsize=8192)
def glyph_bounds(font_bytes: bytes, gid: int) -> tuple[float, float, float, float] | None:
    """One glyph's outline box in font units (y up), or None if it has no ink."""
    tt = _tt_font(font_bytes)
    order = tt.getGlyphOrder()
    if gid < 0 or gid >= len(order):
        return None
    pen = BoundsPen(tt.getGlyphSet())
    tt.getGlyphSet()[order[gid]].draw(pen)
    if pen.bounds is None:
        return None
    x0, y0, x1, y1 = pen.bounds
    return (float(x0), float(y0), float(x1), float(y1))


class _OutlinePen(BasePen):
    """Collects points on an outline. ``BasePen`` splits composite glyphs and TrueType's
    packed curves into single curves; joining packed control points directly would cut
    corners in rotated text."""

    def __init__(self, glyph_set: object) -> None:
        super().__init__(glyph_set)
        self.points: list[tuple[float, float]] = []

    def _moveTo(self, pt: tuple[float, float]) -> None:
        self.points.append(pt)

    _lineTo = _moveTo

    def _curveToOne(self, p1: tuple[float, float], p2: tuple[float, float], p3: tuple[float, float]) -> None:
        p0 = self._getCurrentPoint()
        # At text sizes one font unit is far below a pixel, so a few points are enough.
        for i in range(1, 9):
            t = i / 8
            u = 1.0 - t
            a, b, c, d = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
            self.points.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                                a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))


@lru_cache(maxsize=4096)
def glyph_outline(font_bytes: bytes, gid: int) -> tuple[tuple[float, float], ...]:
    """Points on one glyph's outline in font units (y up), for text that is rotated."""
    tt = _tt_font(font_bytes)
    order = tt.getGlyphOrder()
    if gid < 0 or gid >= len(order):
        return ()
    glyph_set = tt.getGlyphSet()
    pen = _OutlinePen(glyph_set)
    glyph_set[order[gid]].draw(pen)
    return tuple(pen.points)


@lru_cache(maxsize=4096)
def glyph_svg_path(font_bytes: bytes, gid: int) -> str:
    """Exact SVG path commands for one decomposed glyph in font units."""
    tt = _tt_font(font_bytes)
    order = tt.getGlyphOrder()
    if gid < 0 or gid >= len(order):
        return ""
    glyph_set = tt.getGlyphSet()
    recording = DecomposingRecordingPen(glyph_set)
    glyph_set[order[gid]].draw(recording)
    path = SVGPathPen(glyph_set)
    recording.replay(path)
    return path.getCommands()


def ink_box(font_bytes: bytes, run: GlyphRun) -> Box:
    """The box of the run's outlines in font units, for a run from ``shape()``. A run in a
    finished drawing is in points: use ``glyph_bounds`` for that."""
    placed = [
        (gx + x0, gy + y0, gx + x1, gy + y1)
        for gid, gx, gy in run.glyphs
        if (bounds := glyph_bounds(font_bytes, gid)) is not None
        for x0, y0, x1, y1 in (bounds,)
    ]
    if not placed:
        return Box(0.0, 0.0, 0.0, 0.0)
    x0s, y0s, x1s, y1s = zip(*placed, strict=True)
    return Box(min(x0s), min(y0s), max(x1s), max(y1s))
