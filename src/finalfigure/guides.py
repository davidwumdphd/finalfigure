"""Draw axes, gridlines, legends and colorbars from final positions."""

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from typing import NamedTuple

from finalfigure.geom import (
    GlyphRun, Group, Item, Path as IRPath, Pos, RGB, Rect, Role, Stroke, Symbol, Transform,
)
from finalfigure.scales.color import SequentialColorScale
from finalfigure.scales.continuous import ContinuousScale
from finalfigure.scales.ticks import tick_texts
from finalfigure.text import font_metrics, ink_box, line_height, measure_pt, shape
from finalfigure.theme import ResolvedTheme


WHITE = RGB(1.0, 1.0, 1.0)


def legend_text_size(th: ResolvedTheme, *, fallback: float | None = None) -> float:
    """Resolve opt-in legend type, preserving each guide's own fallback."""
    if th.legend_text_size_pt is not None:
        return th.legend_text_size_pt
    return th.label_size_pt if fallback is None else fallback


def rotate_about(angle_deg: float, anchor: tuple[float, float]) -> Transform:
    """Rotation by ``angle_deg`` about ``anchor``, counterclockwise on the page."""
    rad = math.radians(angle_deg)
    cos = math.cos(rad)
    sin = math.sin(rad)
    ex, ey = anchor
    return Transform(cos, -sin, sin, cos, ex, ey)


def ir_glyphrun(
    font_bytes: bytes,
    text: str,
    size_pt: float,
    font_id: str,
    fill: RGB,
    *,
    weight: int = 400,
) -> GlyphRun:
    """Shape and lower a font-unit run into an IR3 GlyphRun (pt)."""
    run = shape(font_bytes, text)
    s = size_pt / run.upem
    glyphs = tuple((gid, x * s, -y * s) for gid, x, y in run.glyphs)  # fonts have y up
    return GlyphRun(
        font_id=font_id, size=size_pt, glyphs=glyphs,
        text=run.text, byte_ranges=run.byte_ranges, fill=fill, weight=weight,
    )


def dot_symbol(symbol_id: str, radius: float, fill: RGB | None,
               stroke: Stroke | None = None) -> Symbol:
    verbs, points = _dot_geometry(radius)
    return Symbol(id=symbol_id, path=IRPath(verbs, points, fill=fill, stroke=stroke))


def _dot_geometry(radius: float) -> tuple[tuple[str, ...], tuple[float, ...]]:
    k = radius * 0.5522847498307936
    points = (
        radius, 0.0,
        radius, k, k, radius, 0.0, radius,
        -k, radius, -radius, k, -radius, 0.0,
        -radius, -k, -k, -radius, 0.0, -radius,
        k, -radius, radius, -k, radius, 0.0,
    )
    return ("M", "C", "C", "C", "C", "Z"), points


_SYMBOL_TOKEN = re.compile(r"\s*([MLZ,]|[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)\s*")


def _symbol_tokens(d: str) -> list[str]:
    """The commands and numbers of a path. A comma may only stand between two numbers."""
    tokens: list[str] = []
    at = 0
    while at < len(d):
        match = _SYMBOL_TOKEN.match(d, at)
        if match is None:
            raise ValueError(f"invalid symbol path syntax in {d!r}")
        tokens.append(match[1])
        at = match.end()
    for before, token, after in zip(["", *tokens], tokens, [*tokens[1:], ""]):
        if token == "," and (before in ("", *"MLZ,") or after in ("", *"MLZ,")):
            raise ValueError(f"invalid comma placement in symbol path {d!r}")
    return [token for token in tokens if token != ","]


def symbol_path(d: str, scale: float) -> tuple[tuple[str, ...], tuple[float, ...]]:
    """The verbs and points of a shape such as ``"M0,-1L1,1L-1,1Z"``, times ``scale``. Only
    absolute M, L and Z are allowed; as in SVG, more pairs after an M are lines."""
    verbs: list[str] = []
    points: list[float] = []
    command = ""
    tokens = iter(_symbol_tokens(d))
    for token in tokens:
        if token == "Z":
            verbs.append("Z")
            command = ""
        elif token in ("M", "L"):
            command = token
        elif not command:
            raise ValueError(f"stray coordinate {token!r} in {d!r}")
        else:
            y = next(tokens, "")
            if y in ("", "M", "L", "Z"):
                raise ValueError(f"incomplete coordinate pair in symbol path {d!r}")
            points += float(token) * scale, float(y) * scale
            verbs.append(command)
            command = "L"
    return tuple(verbs), tuple(points)


def path_symbol(symbol_id: str, d: str, scale: float, fill: RGB | None,
                stroke: Stroke | None = None) -> Symbol:
    """A symbol with a shape from ``symbol_path``. Without a fill, only its outline shows."""
    verbs, points = symbol_path(d, scale)
    return Symbol(id=symbol_id, path=IRPath(verbs, points, fill=fill, stroke=stroke))


def dot_stroke(th: ResolvedTheme) -> Stroke | None:
    """The theme's dot ring (an opaque stroke on scatter symbols), or None when the
    theme disables it (width 0 -> borderless dots)."""
    if th.dot_stroke_width_pt <= 0.0:
        return None
    return Stroke(color=th.dot_stroke_color, width=th.dot_stroke_width_pt)


def align_dx(align: str, w: float) -> float:
    """Horizontal anchor offset for a run's left origin given the align:
    right -> -w, center -> -w/2, left -> 0. The single alignment-offset source for
    ``place_text`` and the resolvers that anchor a run (e.g. the grid headers)."""
    if align == "right":
        return -w
    if align == "center":
        return -w / 2.0
    return 0.0


def place_text(inter: bytes, text: str, size_pt: float, fill: RGB, *,
               x: float, y: float, align: str, baseline_dy: float = 0.0,
               role: str = "label", weight: int = 400) -> tuple[Pos, GlyphRun]:
    """One line of text at ``(x, y)``: ``align`` sets which part of it sits at x, and
    ``baseline_dy`` moves it down."""
    gr = ir_glyphrun(inter, text, size_pt, role, fill, weight=weight)
    w = measure_pt(inter, text, size_pt)
    return Pos(x + align_dx(align, w), y + baseline_dy), gr


def _ascent(font_bytes: bytes, size: float) -> float:
    m = font_metrics(font_bytes)
    return m.typo_ascender / m.upem * size


def _vega_alphabetic_baseline(size: float) -> float:
    """Vega's font-independent estimate for an alphabetic text baseline.

    Vega rounds ``0.75 * fontSize`` to the nearest pixel; follow that instead of
    deriving axis placement from Inter's typo ascender.
    """
    return float(math.floor(0.75 * size + 0.5))


def _half_x_height(size: float) -> float:
    """How far below its middle a line of text has its baseline. As in Vega, this is 0.30 of
    the size, rounded, and does not use the font's own x-height."""
    return float(math.floor(0.30 * size + 0.5))


def build_x_axis(panel, x_scale: ContinuousScale, inter: bytes, th: ResolvedTheme,
                 title: str) -> Group:
    values = x_scale.ticks(5)
    return bottom_axis(panel, zip(map(x_scale, values), tick_texts(values)), inter, th, title,
                       label_role="label", title_role="title")


# Band x-axis (draw_ticks=False, e.g. a histogram): NO tick marks, and labels +
# title packed tight against the axis so they fit a small canvas. _BAND_LABEL_GAP is
# the label baseline gap below the (tickless) axis; _BAND_LABEL_TITLE_GAP is the
# constant label->title baseline distance.
_BAND_LABEL_GAP = 1.2
_BAND_LABEL_TITLE_GAP = 14.3


def _x_label_left(panel, px: float, width: float, flush: bool) -> float:
    """A tick label's left edge: centred on its tick, or, with ``flush`` (Vega's
    labelFlush), kept inside the panel at its two ends."""
    if flush and abs(px - panel.x) < 1e-6:
        return px
    if flush and abs(px - (panel.x + panel.w)) < 1e-6:
        return px - width
    return px - width / 2.0


def _title_run(title: str, inter: bytes, th: ResolvedTheme, font_id: str) -> tuple[GlyphRun, float]:
    font = th.title_font or inter
    return (ir_glyphrun(font, title, th.title_size_pt, font_id, th.ink, weight=th.title_weight),
            measure_pt(font, title, th.title_size_pt))


def _bottom_title(
    panel: Rect, title: str, y: float, inter: bytes, th: ResolvedTheme, role: str,
) -> tuple[Pos, GlyphRun]:
    run, width = _title_run(title, inter, th, role)
    return Pos(panel.x + (panel.w - width) / 2.0, y), run


def _tick_stroke(th: ResolvedTheme) -> Stroke:
    return Stroke(th.axis_gray, th.axis_width_pt if th.tick_width_pt is None else th.tick_width_pt)


_MINOR_TICK = 0.6  # the length of an unlabeled tick, next to a labeled one


def bottom_axis(
    panel: Rect, ticks: Iterable[tuple[float, str]], inter: bytes, th: ResolvedTheme,
    title: str | None, *, axis_id: str = "axis-x", label_flush: bool = False,
    draw_ticks: bool = True, minor_positions: Iterable[float] = (),
    label_role: str = "axis", title_role: str = "axis",
) -> Group:
    """An x axis from tick positions and labels. ``minor_positions`` get a tick mark but no
    label. Without tick marks, as on a category axis, the labels sit closer to the axis."""
    y = panel.y + panel.h
    stroke = Stroke(th.axis_gray, th.axis_width_pt)
    spine = _hrule(panel.x, panel.x + panel.w, y, stroke)
    items: list[tuple[Pos, Item]] = [(Pos(0.0, 0.0), spine)]
    # Ticked axes use Vega's estimate. Band labels use the font's ascent.
    label_top = y + th.tick_len_pt + th.tick_gap_pt if draw_ticks else y + _BAND_LABEL_GAP
    ascent = (
        _vega_alphabetic_baseline(th.label_size_pt) if draw_ticks
        else _ascent(inter, th.label_size_pt)
    )
    baseline = label_top + ascent

    for x in minor_positions if draw_ticks else ():
        items.append((Pos(0.0, 0.0), _vrule(x, y, y + _MINOR_TICK * th.tick_len_pt, _tick_stroke(th))))
    for x, label in ticks:
        if draw_ticks:
            items.append((Pos(0.0, 0.0), _vrule(x, y, y + th.tick_len_pt, _tick_stroke(th))))
        run = ir_glyphrun(inter, label, th.label_size_pt, label_role, th.ink)
        width = measure_pt(inter, label, th.label_size_pt)
        left = _x_label_left(panel, x, width, label_flush)
        items.append((Pos(left, baseline), run))
    # Scatter retains an empty title run. Other axes pass None to omit it.
    if title is not None:
        if draw_ticks:
            title_y = (
                label_top + th.label_size_pt + th.title_gap_pt
                + _vega_alphabetic_baseline(th.title_size_pt)
            )
        else:
            title_y = baseline + _BAND_LABEL_TITLE_GAP
        items.append(_bottom_title(panel, title, title_y, inter, th, title_role))
    return Group(role="axis", id=axis_id, items=tuple(items))


def build_y_axis(panel, y_scale: ContinuousScale, inter: bytes, th: ResolvedTheme,
                 title: str) -> Group:
    values = y_scale.ticks(5)
    ticks = zip(map(y_scale, values), tick_texts(values))
    items, widest = _left_labels(panel, ticks, inter, th)
    x = _left_title_x(panel, th, widest)
    items.append(_left_title(panel, title, x, inter, th, role="annotation", exact_rotation=True))
    return Group(role="axis", id="axis-y", items=tuple(items))


_Y_LABEL_LINE_GAP = 2.0


def _y_label_metrics(
    lines: Sequence[str], inter: bytes, th: ResolvedTheme,
) -> tuple[float, float, float]:
    # Measure visible ink relative to the first baseline. Font y increases upwards.
    size = th.label_size_pt
    top, bottom = math.inf, -math.inf
    for i, line in enumerate(lines):
        run = shape(inter, line)
        box = ink_box(inter, run)
        if box.y0 == box.y1:
            continue
        dy = i * (size + _Y_LABEL_LINE_GAP)
        top = min(top, dy - box.y1 * size / run.upem)
        bottom = max(bottom, dy - box.y0 * size / run.upem)
    if top == math.inf:
        top = bottom = 0.0
    baseline = (_half_x_height(size) if len(lines) == 1 or th.y_label_first_line
                else -(top + bottom) / 2.0)
    return baseline, baseline + top, baseline + bottom


def _left_labels(
    panel: Rect, ticks: Iterable[tuple[float, str]], inter: bytes, th: ResolvedTheme,
    *, draw_ticks: bool = True, draw_spine: bool = True,
) -> tuple[list[tuple[Pos, Item]], float]:
    items: list[tuple[Pos, Item]] = []
    stroke = Stroke(th.axis_gray, th.axis_width_pt)
    if draw_spine:
        spine = _vrule(panel.x, panel.y, panel.y + panel.h, stroke)
        items.append((Pos(0.0, 0.0), spine))
    right = panel.x - th.tick_len_pt - th.tick_gap_pt
    half_x = _half_x_height(th.label_size_pt)
    line_height = th.label_size_pt + _Y_LABEL_LINE_GAP
    widest = 0.0
    for y, label in ticks:
        if draw_ticks:
            tick = _hrule(panel.x - th.tick_len_pt, panel.x, y, _tick_stroke(th))
            items.append((Pos(0.0, 0.0), tick))
        lines = label.split("\n")
        baseline = half_x if len(lines) == 1 else _y_label_metrics(lines, inter, th)[0]
        for i, line in enumerate(lines):
            run = ir_glyphrun(inter, line, th.label_size_pt, "label", th.ink)
            width = measure_pt(inter, line, th.label_size_pt)
            widest = max(widest, width)
            items.append((Pos(right - width, y + baseline + i * line_height), run))
    return items, widest


def _left_title_x(panel: Rect, th: ResolvedTheme, widest: float) -> float:
    right = panel.x - th.tick_len_pt - th.tick_gap_pt
    return right - widest - th.title_gap_pt - th.y_title_outset_pt


def _left_title(
    panel: Rect, title: str, x: float, inter: bytes, th: ResolvedTheme, *,
    role: Role = "axis", suffix: str = "", exact_rotation: bool = False,
) -> tuple[Pos, Group]:
    run, width = _title_run(title, inter, th, "title")
    y = panel.y + (panel.h + width) / 2.0
    # Scatter stores exact zeros where rotate_about computes cos(pi/2).
    if exact_rotation:
        rotation = Transform(0.0, -1.0, 1.0, 0.0, x, y)
    else:
        rotation = rotate_about(90.0, (x, y))
    return Pos(0.0, 0.0), Group(
        role=role, id=f"axis-y-title{suffix}", items=((Pos(0.0, 0.0), run),), transform=rotation,
    )


def _rotated_label(
    level: str, anchor: tuple[float, float], angle: float,
    inter: bytes, th: ResolvedTheme, role: Role,
) -> tuple[Group, float]:
    run = ir_glyphrun(inter, level, th.label_size_pt, "label", th.ink)
    width = measure_pt(inter, level, th.label_size_pt)
    # The local origin is the right edge of the alphabetic baseline.
    group = Group(
        role=role, id=f"xlabel/{level}", items=((Pos(-width, 0.0), run),),
        transform=rotate_about(angle, anchor),
    )
    return group, width


def build_rotated_band_x_axis(panel, band, inter: bytes, th: ResolvedTheme,
                              *, label_angle: float, label_dy: float,
                              title: str = "",
                              draw_ticks: bool = False) -> Group:
    """A bottom category axis with labels rotated about their right end. ``label_angle`` is
    in SVG degrees, so -45 rises to the right."""
    y_base = panel.y + panel.h
    stroke = Stroke(th.axis_gray, th.axis_width_pt)
    spine = _hrule(panel.x, panel.x + panel.w, y_base, stroke)
    items: list[tuple[Pos, Item]] = [(Pos(0.0, 0.0), spine)]
    label_widths: list[float] = []
    for level in band.levels:
        cx = band.center(level)
        if draw_ticks:
            tick = _vrule(cx, y_base, y_base + th.tick_len_pt, _tick_stroke(th))
            items.append((Pos(0.0, 0.0), tick))
        anchor = (cx, y_base + label_dy)
        rot, width = _rotated_label(level, anchor, -label_angle, inter, th, "axis")
        label_widths.append(width)
        items.append((Pos(0.0, 0.0), rot))
    if title:
        rad = math.radians(label_angle)
        label_extent = max(
            (
                abs(width * math.sin(rad))
                + abs(th.label_size_pt * math.cos(rad))
                for width in label_widths
            ),
            default=th.label_size_pt,
        )
        title_y = (
            y_base
            + label_dy
            + label_extent
            + th.title_gap_pt
            + _vega_alphabetic_baseline(th.title_size_pt)
        )
        items.append(_bottom_title(panel, title, title_y, inter, th, "axis"))
    return Group(role="axis", id="axis-x", items=tuple(items))


def _point_swatch(
    cx: float, cy: float, radius: float, fill: RGB | None, ring: Stroke | None, shape: str = "",
) -> IRPath:
    verbs, points = symbol_path(shape, radius) if shape else _dot_geometry(radius)
    translated = tuple(v + (cx if i % 2 == 0 else cy) for i, v in enumerate(points))
    return IRPath(verbs, translated, fill=fill, stroke=ring)


def _rect_swatch(left: float, top: float, right: float, bottom: float, fill: RGB) -> IRPath:
    return IRPath(("M", "L", "L", "L", "Z"), (left, top, right, top, right, bottom, left, bottom), fill=fill)


class Swatch(NamedTuple):
    """How a legend shows one group: a "circle" or the ``shape`` path of its points, a "line",
    or the theme's square, by ``kind``."""

    kind: str
    fill: RGB | None
    shape: str = ""
    stroke: Stroke | None = None
    dash: tuple[float, ...] = ()


def _draw_swatch(swatch: Swatch, left: float, top: float, size: float, th: ResolvedTheme, *, circle: bool) -> IRPath:
    """The symbol in a square of ``size``. ``circle`` draws a circle for the theme's square."""
    r = size / 2.0
    if swatch.kind == "line":
        # A pattern longer than the swatch is shrunk, or its gaps would not show.
        period = sum(swatch.dash)
        scale = size / (period + swatch.dash[0]) if period >= size else 1.0
        return _hrule(left, left + size, top + r, Stroke(swatch.fill, 2.0, dash=tuple(scale * part for part in swatch.dash)))
    if swatch.kind == "circle":
        return _point_swatch(left + r, top + r, r, swatch.fill, swatch.stroke, swatch.shape)
    if circle:
        return _point_swatch(left + r, top + r, r, swatch.fill, swatch.stroke or dot_stroke(th))
    return replace(_rect_swatch(left, top, left + size, top + size, swatch.fill), stroke=swatch.stroke)


def build_legend_grid(panel: Rect, swatches: Mapping[str, Swatch], inter: bytes,
                      th: ResolvedTheme, *, size_pt: float, n_cols: int,
                      top_y: float) -> Group:
    """A legend of ``n_cols`` columns, filled row by row and centred on the panel."""
    swatch_d = 10.0  # r=5 circle
    label_gap = 6.0
    col_pad = 16.0
    row_pad = 6.0
    asc = _ascent(inter, size_pt)
    cell_w = [swatch_d + label_gap + measure_pt(inter, label, size_pt)
              for label in swatches]
    n_rows = (len(swatches) + n_cols - 1) // n_cols
    col_w = [max([cell_w[r * n_cols + c] for r in range(n_rows)
                  if r * n_cols + c < len(swatches)] or [0.0]) + col_pad
             for c in range(n_cols)]
    total_w = sum(col_w) - col_pad
    x0 = panel.x + panel.w / 2.0 - total_w / 2.0
    row_h = swatch_d + row_pad
    items: list[tuple[Pos, object]] = []
    for i, (label, swatch) in enumerate(swatches.items()):
        r_i, c_i = i // n_cols, i % n_cols
        cx0 = x0 + sum(col_w[:c_i])
        cy = top_y + r_i * row_h + swatch_d / 2.0
        items.append((Pos(0.0, 0.0), _draw_swatch(swatch, cx0, cy - swatch_d / 2.0, swatch_d, th, circle=True)))
        gr = ir_glyphrun(inter, label, size_pt, "label", th.ink)
        items.append((Pos(cx0 + swatch_d + label_gap, cy + asc / 2.0 - 1.0), gr))
    return Group(role="legend", id="legend-grid", items=tuple(items))


def left_axis(
    panel: Rect, ticks: Iterable[tuple[float, str]], inter: bytes, th: ResolvedTheme,
    title: str, *, suffix: str = "", draw_ticks: bool = True, draw_spine: bool = True,
    minor_positions: Iterable[float] = (),
) -> Group:
    """A y axis from tick positions and labels. A label may have several lines.
    ``minor_positions`` get a tick mark but no label."""
    items, widest = _left_labels(panel, ticks, inter, th, draw_ticks=draw_ticks, draw_spine=draw_spine)
    for y in minor_positions if draw_ticks else ():
        items.append((Pos(0.0, 0.0), _hrule(panel.x - _MINOR_TICK * th.tick_len_pt, panel.x, y, _tick_stroke(th))))
    if title:
        items.append(_left_title(panel, title, _left_title_x(panel, th, widest), inter, th, suffix=suffix))
    return Group(role="axis", id=f"axis-y{suffix}", items=tuple(items))


LEGEND_ENTRY_GAP = 11.0  # between two names in a row


def legend_entry_width(inter: bytes, label: str, th: ResolvedTheme) -> float:
    return th.swatch_pt + th.legend_text_gap_pt + measure_pt(inter, label, legend_text_size(th))


def build_legend(at: Pos, swatches: Mapping[str, Swatch], inter: bytes, th: ResolvedTheme, *, row: bool = False) -> Group:
    """One swatch and label per level, from ``at``, the top left corner, down or in a ``row``."""
    size_pt = legend_text_size(th)
    items: list[tuple[Pos, object]] = []
    asc = _ascent(inter, size_pt)
    row_h = line_height(inter, size_pt) + th.legend_row_extra_pt
    for i, (label, swatch) in enumerate(swatches.items()):
        top = at.y if row else at.y + i * row_h
        items.append((Pos(0.0, 0.0), _draw_swatch(swatch, at.x, top, th.swatch_pt, th, circle=th.swatch_circle)))
        gr = ir_glyphrun(inter, label, size_pt, "label", th.ink)
        items.append((Pos(at.x + th.swatch_pt + th.legend_text_gap_pt, top + asc * 0.85), gr))
        if row:
            at = Pos(at.x + legend_entry_width(inter, label, th) + LEGEND_ENTRY_GAP, at.y)
    return Group(role="legend", id="legend", items=tuple(items))


# Colorbar geometry. The strip is a fixed-width vertical gradient right of the
# panel, HIGH value at the top (the Vega colorbar convention). The smooth gradient is
# approximated by _COLORBAR_SEGMENTS discrete filled rects (vector + deterministic +
# Illustrator-editable). The strip width comes from the caller's rect.w. The count is
# high enough that the per-step colour change is sub-perceptual (reads as smooth).
_COLORBAR_SEGMENTS = 256
_COLORBAR_WIDTH = 12.0
_COLORBAR_TICK_LEN = 3.0
_COLORBAR_TICK_GAP = 3.0
_COLORBAR_TITLE_DY = 8.0


def build_colorbar(rect: Rect, color_scale: SequentialColorScale, ticks: Sequence[float],
                   tick_labels: Sequence[str], title: str, inter: bytes,
                   th: ResolvedTheme, *, title_size: float) -> Group:
    """A vertical colorbar in ``rect``, high values at the top, with ticks, labels and title."""
    d0, d1 = color_scale.domain
    span = (d1 - d0) or 1.0
    x0, w, h = rect.x, rect.w, rect.h
    seg_h = h / _COLORBAR_SEGMENTS
    items: list[tuple[Pos, object]] = []
    # Segments: i == 0 is the TOP (high value); fill sampled at the segment midpoint.
    # Each segment is drawn from its top to the strip BOTTOM, and segments are emitted
    # top-to-bottom, so each overpaints the previous. Every visible boundary is then one
    # opaque fill over another (not a fill abutting the background), which removes the
    # per-segment antialiasing seam a raster renderer leaves between two abutting fills;
    # the union is exactly the strip rect.
    y_bottom = rect.y + h
    for i in range(_COLORBAR_SEGMENTS):
        top = rect.y + i * seg_h
        frac = 1.0 - (i + 0.5) / _COLORBAR_SEGMENTS  # 1.0 at top -> high value
        v = d0 + frac * (d1 - d0)
        seg = _rect_swatch(x0, top, x0 + w, y_bottom, color_scale(v))
        items.append((Pos(0.0, 0.0), seg))
    if outline := dot_stroke(th):  # the bar shows the colors of dots, so it has their outline
        corners = (x0, rect.y, x0 + w, rect.y, x0 + w, y_bottom, x0, y_bottom)
        items.append((Pos(0.0, 0.0), IRPath(("M", "L", "L", "L", "Z"), corners, stroke=outline)))
    # Ticks + labels: value maps to y with high at top (rect.y), low at bottom.
    size = legend_text_size(th)
    asc = _ascent(inter, size)
    stroke = Stroke(th.axis_gray, th.axis_width_pt)
    for v, lab in zip(ticks, tick_labels):
        ty = rect.y + (1.0 - (v - d0) / span) * h
        tick = _hrule(x0 + w, x0 + w + _COLORBAR_TICK_LEN, ty, stroke)
        items.append((Pos(0.0, 0.0), tick))
        gr = ir_glyphrun(inter, lab, size, "label", th.ink)
        lx = x0 + w + _COLORBAR_TICK_LEN + _COLORBAR_TICK_GAP
        items.append((Pos(lx, ty + asc * 0.5), gr))
    # Title above the strip. An explicit empty legend title suppresses only this
    # run while retaining the colorbar and tick labels.
    if title:
        title_gr = ir_glyphrun(inter, title, title_size, "label", th.ink)
        items.append((Pos(x0, rect.y - _COLORBAR_TITLE_DY), title_gr))
    return Group(role="legend", id="colorbar", items=tuple(items))


def _hrule(x0: float, x1: float, y: float, stroke: Stroke) -> IRPath:
    return IRPath(verbs=("M", "L"), points=(x0, y, x1, y), stroke=stroke)


def _vrule(x: float, y0: float, y1: float, stroke: Stroke) -> IRPath:
    return IRPath(verbs=("M", "L"), points=(x, y0, x, y1), stroke=stroke)


def build_gridlines(clip: Rect, xs: Iterable[float], ys: Iterable[float], th: ResolvedTheme, *,
                    id_suffix: str, color: RGB | None = None, dash: tuple[float, ...] = ()) -> Group:
    """Lines across the panel at the given positions, unless the theme has none."""
    if not th.gridlines:
        xs = ys = ()
    stroke = Stroke(color if color is not None else th.gridline_color, th.gridline_width_pt, dash=dash)
    lines = [_vrule(x, clip.y, clip.y + clip.h, stroke) for x in xs]
    lines += [_hrule(clip.x, clip.x + clip.w, y, stroke) for y in ys]
    return Group(role="axis", id=f"grid/{id_suffix}", items=tuple((Pos(0.0, 0.0), line) for line in lines))
