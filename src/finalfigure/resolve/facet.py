"""Draw one panel per facet value, all sharing their scales."""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from functools import partial

from finalfigure import guides
from finalfigure.fonts import FaceSet
from finalfigure.geom import (
    RGB,
    Document,
    Group,
    Item,
    Pos,
    Rect,
    Stroke,
    Symbol,
)
from finalfigure.resolve.cartesian._checks import _HEX, check_hidden, check_positions, check_text
from finalfigure.resolve.cartesian._infer import (
    _PASSES,
    _TICK_LABEL_GAP_EM,
    NUMBER_SCALES,
    _lines_fit,
    _tick_label_size,
    axis_spec,
    axis_numbers,
    fit_axis,
    infer_frame,
    legend_row,
    mark_pad,
    x_label_reach,
)
from finalfigure.resolve.cartesian._chrome import _legend_suppressed
from finalfigure.resolve.cartesian._marks import Drawn, Plot, _group_indices, _rect_path
from finalfigure.resolve.cartesian._resolve import _legend, draw_marks
from finalfigure.resolve.cartesian._scales import axis_number, check_scale, position_scale, runs_backward
from finalfigure.resolve.clearance import (
    _authored_domain_axes,
    _validate_inferred_mark_clearance,
)
from finalfigure.resolve.pipeline import ResolvedFigure
from finalfigure.scales.autorange import Extreme
from finalfigure.spec.data import Table
from finalfigure.spec.nodes import (
    BandScale,
    CategoricalScale,
    FacetGrid,
    Figure,
    LinearScale,
    Segment,
    TemporalScale,
)
from finalfigure.text import line_height, measure_pt
from finalfigure.theme import ResolvedTheme, hex_rgb

# --- facets -------------------------------------------------------------------

_FS_HEADER_DY = 6.0       # facet header baseline above each panel top (visual)

_AUTO_FACET_COL_GAP = 12.0
_STRIP_GAP = 7.0          # between panels that have a strip
_STRIP_EM = 1.8           # strip height
_STRIP_WEIGHT = 600
_BOX = hex_rgb("#94A3B8")  # for frame=True in a theme without a box color
_BOX_WIDTH = 0.75
_NO_X_CATEGORIES = "a facet x axis cannot hold categories; put them on y"
_AUTO_FACET_MIN_PANEL = 36.0
_AUTO_FACET_MAX_COLS = 12
_AUTO_FACET_MAX_ROWS = 12


@dataclass(frozen=True)
class _Panel:
    value: str
    clip: Rect
    left: bool     # in the first column, so it has the y axis
    bottom: bool   # nothing below it, so it has an x axis


@dataclass(frozen=True)
class _Insets:
    """Room inside each panel's box for value columns and for the strip that holds its name."""

    left: float = 0.0
    right: float = 0.0
    strip: float = 0.0


def _printable_facet_value(value: object) -> str:
    if value is None or (
        isinstance(value, float) and not math.isfinite(value)
    ):
        raise ValueError("automatic facet values must be finite, printable labels")
    label = str(value)
    if not label or not label.strip():
        raise ValueError("automatic facet values must be non-empty printable labels")
    if any(unicodedata.category(char).startswith("C") for char in label):
        raise ValueError(
            f"automatic facet value {label!r} contains a control character"
        )
    return label


def _auto_facet_order(layout: FacetGrid, table: Table) -> tuple[str, ...]:
    column = table.column(layout.facet_field)
    observed = column.in_order(_printable_facet_value(value) for value in column.values)
    if not observed:
        raise ValueError("automatic facet needs at least one observed facet value")
    if not layout.facet_order:
        return observed

    declared = tuple(_printable_facet_value(value) for value in layout.facet_order)
    if len(set(declared)) != len(declared):
        raise ValueError("automatic facet order must contain unique values")
    missing = sorted(set(observed) - set(declared))
    extra = sorted(set(declared) - set(observed))
    if missing or extra:
        raise ValueError(
            "automatic facet order must exactly cover observed values; "
            f"missing={missing!r}, extra={extra!r}"
        )
    return declared


def _facet_levels(layout: FacetGrid, table: Table) -> tuple[str, ...]:
    """The facet values in the order of their panels."""
    order = _auto_facet_order(layout, table)
    if layout.cols > len(order):
        raise ValueError("automatic facet cols must be between 1 and the facet count")
    if layout.cols > _AUTO_FACET_MAX_COLS or len(order) > _AUTO_FACET_MAX_ROWS * layout.cols:
        raise ValueError("automatic facet is limited to 12 columns and 12 rows")
    return order


def _strip_and_box(layout: FacetGrid, theme: ResolvedTheme) -> tuple[RGB | None, RGB | None]:
    """The color behind each panel's name and around each panel, or None for neither."""
    strip = hex_rgb(layout.strip_fill) if layout.strip_fill else None
    if layout.frame is False:
        return strip, None
    return strip or theme.facet_strip, theme.facet_box or (_BOX if layout.frame else None)


def _header_weight(layout: FacetGrid, theme: ResolvedTheme, faces: FaceSet) -> int:
    return _STRIP_WEIGHT if any(_strip_and_box(layout, theme)) and _STRIP_WEIGHT in faces.weights() else 400


def _has_strips(layout: FacetGrid, fig: Figure, theme: ResolvedTheme) -> bool:
    return (len(fig.layers) > 1 or any(_strip_and_box(layout, theme)) or bool(layout.panel_fill)
            or isinstance(fig.scales.get("y"), BandScale)
            or isinstance(fig.layers[0].mark, Segment))


def _check_facet(fig: Figure, ir1: ResolvedFigure, table: Table, layout: FacetGrid) -> None:
    """Reject what a grid of panels does not draw."""
    if fig.annotations:
        raise ValueError("automatic facet does not support annotations")
    for name in ("strip_fill", "panel_fill"):
        fill = getattr(layout, name)
        if fill and not _HEX.fullmatch(fill):
            raise ValueError(f"facet {name} requires a #RRGGBB color")
    base = next((layer for layer, resolved in zip(fig.layers, ir1.layers, strict=True)
                 if resolved.mark_kind != "text"), None)
    if base is None or not base.key:
        raise ValueError(
            "facets need a key column that names each row uniquely. Set key on the first layer that isn't "
            "ff.text(), as in .add(ff.point(), key='id', ...)")
    for authored, layer in zip(fig.layers, ir1.layers, strict=True):
        channels = set(authored.channels)
        if layer.mark_kind == "text":
            if not layer.text_field or channels - {"x", "y", "text", "color"}:
                raise ValueError("facet text requires text and y fields with optional x and color")
            if layer.x_const is not None and (isinstance(layer.x_const, str) or not math.isfinite(layer.x_const)):
                raise ValueError(f"facet text x must be a finite number, got {layer.x_const!r}")
            if layer.text_format and table.column(layer.text_field, printed=True).dtype == "str":
                raise ValueError(f"facet text format {layer.text_format!r} needs numbers, "
                                 f"but column {layer.text_field!r} holds text")
        elif layer.mark_kind not in ("point", "line", "segment"):
            raise ValueError("automatic facets support Point, Line, Segment and row Text layers")
        elif unsupported := sorted(channels - {"x", "y", "x2", "y2", "color"}):
            raise ValueError(f"unsupported facet channels {unsupported}")
        elif layer.spread:
            raise ValueError("facet panels do not support spread; put one figure per panel on ff.page() instead")
        if authored.key is not None and authored.key != base.key:
            raise ValueError("facet layers must share a stable key")
        if layout.facet_field in (layer.x_field, layer.y_field, layer.x2_field,
                                   layer.y2_field, authored.key):
            raise ValueError("automatic facet field must be distinct from position fields and key")
    if len({layer.color_field for layer in ir1.layers} - {None}) > 1:
        raise ValueError("facet layers must share one categorical color field")

    allowed = {"x": NUMBER_SCALES, "y": (*NUMBER_SCALES, BandScale), "color": CategoricalScale}
    for channel, scale in fig.scales.items():
        if channel not in allowed:
            raise ValueError(f"automatic facet does not support a {channel!r} scale")
        if not isinstance(scale, allowed[channel]):
            raise ValueError("automatic facet color must be categorical" if channel == "color" else _NO_X_CATEGORIES)

    for guide in fig.guides:
        if guide.kind == "grid":
            raise ValueError("automatic facet does not support explicit grid guides")
        if guide.kind == "axis":
            if guide.channel not in ("x", "y"):
                raise ValueError("automatic facet axis guides must target x or y")
            if guide.ticks is False or guide.label_angle:
                raise ValueError("automatic facet does not support suppressed ticks or rotated axis labels")
        elif guide.channel not in ("color", "none"):
            raise ValueError("automatic facet legend guides must target color or none")
        elif guide.orient.endswith("-grid") or guide.values is not None:
            raise ValueError("automatic facet does not support custom legend orientation or values")


def _header_height(theme: ResolvedTheme, inset: _Insets) -> float:
    return inset.strip or theme.label_size_pt + 4.0


def _place_panels(
    layout: FacetGrid, ir1: ResolvedFigure, figure: Figure, plot: Rect, order: tuple[str, ...],
    faces: FaceSet, inset: _Insets, label_reach: tuple[float, float],
) -> list[_Panel]:
    """Divide the plot into equal panels, row by row."""
    theme, cols, inter = ir1.theme, layout.cols, faces.regular
    rows = math.ceil(len(order) / cols)
    header = _header_height(theme, inset)
    row_gap = header + (_STRIP_GAP if inset.strip else 6.0)
    gap = (_STRIP_GAP if inset.strip else _AUTO_FACET_COL_GAP) + inset.left + inset.right
    bottom = range(max(0, len(order) - cols), len(order))
    if any((i + 1) % cols for i in bottom[:-1]):
        # Two neighbors both have x tick labels, so their end labels need a visible gap.
        gap = max(gap, sum(label_reach) + _TICK_LABEL_GAP_EM * theme.label_size_pt)
    w = (plot.w - inset.left - inset.right - (cols - 1) * gap) / cols
    h = (plot.h - header - (rows - 1) * row_gap) / rows
    if w + 2.0 * inset.left < _AUTO_FACET_MIN_PANEL or h < _AUTO_FACET_MIN_PANEL:  # as wide as its box
        raise ValueError(
            f"automatic facet leaves {w:.1f}x{h:.1f}pt panels; "
            "enlarge the figure or use fewer columns/facets"
        )

    header_face = faces.at(_header_weight(layout, theme, faces))
    for value in order:
        if measure_pt(header_face, value, theme.label_size_pt) > w + inset.left + inset.right:
            raise ValueError(f"automatic facet header {value!r} is wider than its panel")
    if ir1.x_title and measure_pt(theme.title_font or inter, ir1.x_title, theme.title_size_pt) > (plot.w if inset.strip else w):
        raise ValueError("automatic facet x-axis title is wider than a panel")
    if ir1.y_title and measure_pt(theme.title_font or inter, ir1.y_title, theme.title_size_pt) > (plot.h - header if inset.strip else h):
        raise ValueError("automatic facet y-axis title is taller than its panels")
    left, top = plot.x + inset.left, plot.y + header
    if ir1.sorted_orgs and not _legend_suppressed(figure) and not legend_row(figure, ir1, inter):
        row_h = line_height(inter, guides.legend_text_size(theme)) + theme.legend_row_extra_pt
        if top + len(ir1.sorted_orgs) * row_h > ir1.height_pt - theme.page_margin_pt:
            raise ValueError("automatic facet legend does not fit within the page")

    return [
        _Panel(value, Rect(left + col * (w + gap), top + row * (h + row_gap), w, h), col == 0, i in bottom)
        for i, value in enumerate(order) for row, col in [divmod(i, cols)]
    ]


def _facet_panel_table(table: Table, indices: list[int]) -> Table:
    columns = tuple(
        replace(column, values=tuple(column.values[i] for i in indices), read=())
        for column in table.columns
    )
    return Table(
        columns=columns,
        keys=tuple(table.keys[index] for index in indices),
        n=len(indices),
    )


def _facet_inputs(
    fig: Figure, ir1: ResolvedFigure, table: Table, faces: FaceSet, positions: dict[str, float],
    scales: dict[str, object], size: tuple[float, float],
) -> tuple[ResolvedFigure, _Insets, dict[str, list[Extreme]]]:
    # Use one width for each value column across every panel, including sparse ones.
    margin = max(6., ir1.theme.label_size_pt * 0.7)
    right = margin
    layers = []
    fields: dict[str, dict[str, float]] = {"x": {}, "y": {}}
    extremes: dict[str, list[Extreme]] = {"x": [], "y": []}
    for layer in ir1.layers:
        if layer.text_field:
            font = faces.at(layer.text_weight)
            font_size = layer.text_size or ir1.theme.label_size_pt
            width = max(measure_pt(font, format(value, layer.text_format), font_size)
                        for value in table.column(layer.text_field, printed=True).values)
            align = guides.align_dx(layer.align, width)
            left = align + layer.dx
            x_pad = max(abs(left), abs(left + width))
            y_pad = font_size / 2 + abs(layer.dy)
            if layer.x_const is not None:
                extremes["x"].append(Extreme(axis_number(fig.scales.get("x"), layer.x_const), x_pad))
            elif layer.x_field is None:
                offset = right + 3.0 + layer.dx
                layer = replace(layer, dx=offset - align)
                right = offset + width + margin
        else:
            if layer.mark_kind == "line" and positions:
                raise ValueError("facet Line requires a numeric y axis")
            x_pad = mark_pad(layer, table, ir1, scales, *size, table.column(fig.layout.facet_field).values)
            y_pad = x_pad
        layers.append(layer)
        for channel, pad, names in (("x", x_pad, (layer.x_field, layer.x2_field)),
                                    ("y", y_pad, (layer.y_field, layer.y2_field))):
            for field in names:
                if field is None:
                    continue
                if channel == "y" and positions:
                    missing = set(map(str, table.column(field).values)) - positions.keys()
                    if missing:
                        raise ValueError(f"facet y values absent from band levels: {sorted(missing)}")
                else:
                    fields[channel][field] = max(pad, fields[channel].get(field, 0.0))

    rows = list(range(table.n))
    for channel, pads in fields.items():
        for field, pad in pads.items():
            values = axis_numbers(fig.scales.get(channel), table.column(field), rows, channel)
            # For a fixed padding, only the two outermost values can constrain the scale.
            extremes[channel].extend((Extreme(min(values), pad), Extreme(max(values), pad)))
    inset = _Insets()
    if _has_strips(fig.layout, fig, ir1.theme):
        inset = _Insets(margin, right, _STRIP_EM * ir1.theme.label_size_pt)
    return replace(ir1, layers=tuple(layers)), inset, extremes


def _plan_layer_grid(
    fig: Figure, ir1: ResolvedFigure, table: Table, faces: FaceSet,
    order: tuple[str, ...],
) -> tuple[Figure, ResolvedFigure, list[_Panel], dict[str, float], _Insets]:
    layout = fig.layout
    scales = dict(fig.scales)
    band = scales.get("y")
    positions: dict[str, float] = {}
    if isinstance(band, BandScale):
        check_scale(band, "y")
        positions = {level: float(i) for i, level in enumerate(reversed(band.levels))}
        scales["y"] = LinearScale(
            domain=[-0.5, len(positions) - 0.5],
            ticks=list(positions.values()), tick_labels=list(positions),
        )
    inputs = partial(_facet_inputs, fig, ir1, table, faces, positions)
    ir1, inset, extremes = inputs(fig.scales, (ir1.width_pt / layout.cols, ir1.height_pt))
    guide_ir = replace(ir1, layers=tuple(layer for layer in ir1.layers if not layer.text_field))
    w, h = ir1.width_pt / layout.cols, ir1.height_pt / math.ceil(len(order) / layout.cols)
    for step in range(_PASSES):
        effective = dict(scales)
        for channel, length in (("x", w), ("y", h)):
            if channel == "y" and positions:
                continue
            effective[channel] = fit_axis(
                scales.get(channel) or LinearScale(), channel, length, extremes[channel], [],
                _tick_label_size(fig, ir1.theme, channel, faces.regular),
            )
        figure = fig.clone(scales=effective)
        # Row labels already have space in each panel, separate from the page legend.
        left, right = x_label_reach(figure, ir1.theme, faces, Rect(0.0, 0.0, w, h))
        plot = infer_frame(figure, guide_ir, table, faces, label_reach=(left - inset.left, right - inset.right))
        panels = _place_panels(layout, ir1, figure, plot, order, faces, inset, (left, right))
        clip = panels[0].clip
        fits = _lines_fit(fig, figure, ir1, table, clip, table.column(layout.facet_field).values)
        if fits and ((w, h) == (clip.w, clip.h) or step > 1):
            break
        w, h = clip.w, clip.h
        if not fits:  # how far a sharp corner reaches depends on the panel and its axes
            wanted = inputs(effective, (w, h))[2]
            extremes = {channel: [max(pair, key=lambda extreme: extreme.pad_pt) for pair in zip(extremes[channel], wanted[channel])]
                        for channel in extremes}
    return figure, ir1, panels, positions, inset


def _resolve_auto_facet(
    fig: Figure, ir1: ResolvedFigure, table: Table, faces: FaceSet,
) -> Document:
    layout = fig.layout
    _check_facet(fig, ir1, table, layout)
    x, y = (axis_spec(fig, ir1, table, channel) for channel in ("x", "y"))
    if isinstance(x, BandScale):
        raise ValueError(_NO_X_CATEGORIES)
    fig = fig.clone(scales={**fig.scales, "x": x, "y": LinearScale() if isinstance(y, TemporalScale) else y})
    order = _facet_levels(layout, table)
    # Facet ticks are drawn at the label size.
    if not _has_strips(layout, fig, ir1.theme):
        ir1 = replace(ir1, theme=replace(ir1.theme, tick_label_size_pt=None))
    figure, ir1, panels, positions, inset = _plan_layer_grid(fig, ir1, table, faces, order)
    x_spec, y_spec = figure.scales["x"], figure.scales["y"]
    declared_x, declared_y = _authored_domain_axes(fig)
    first, last = panels[0].clip, panels[-1].clip
    right = max(panel.clip.x for panel in panels) + first.w
    union = Rect(first.x, first.y, right - first.x, last.y + last.h - first.y)
    by_panel = _group_indices(table, layout.facet_field)
    origin = Pos(0.0, 0.0)
    symbols: dict[str, Symbol] = {}
    drawn: list[tuple[Pos, Item]] = []
    text: list[Group] = []
    marks: list[list[Drawn]] = [[] for _ in ir1.layers]
    for panel in panels:
        source, clip = _facet_panel_table(table, by_panel[panel.value]), panel.clip
        x_scale = position_scale(x_spec, clip.x, clip.x + clip.w)
        y_scale = position_scale(y_spec, clip.y + clip.h, clip.y)
        if positions:
            def y_scale(value: object, scale: Callable[[object], float] = y_scale) -> float:
                return scale(positions[str(value)])
        for layer in ir1.layers:
            check_positions(layer, source, ir1.color, clip, x_scale, y_scale)
        plot = Plot(ir1, clip, x_scale, y_scale, faces, symbols, backward=runs_backward(x_spec))
        groups = draw_marks(source, plot)
        check_hidden(ir1.layers, groups, plot.drawn, symbols, faces)
        for total, here in zip(marks, plot.drawn, strict=True):
            total += here
        text += [group for layer, group in zip(ir1.layers, groups, strict=True) if layer.mark_kind == "text"]
        items = tuple((origin, replace(group, id=f"{panel.value}/{index}/{group.id}"))
                      for index, group in enumerate(groups))
        # Check against this panel, because the drawing has one clip around them all.
        alone = Group("root", "root", (
            (origin, Group("panel", "panel", (), clip=clip)), (origin, Group("mark", "data-marks", items))))
        _validate_inferred_mark_clearance(
            Document(ir1.width_pt, ir1.height_pt, alone, symbols=tuple(symbols.values())),
            check_x=not declared_x, check_y=not declared_y, context=f"facet panel {panel.value!r}")
        drawn += items
    chrome = _facet_chrome(figure, panels, union, ir1, table, faces, inset, marks)
    check_text([*(group for _, group in chrome), *text], faces)

    # compare.plot_rect uses the first panel clip as the plot area.
    root = Group("root", "root", (
        (origin, Group("panel", "panel", clip=union)), *chrome,
        (origin, Group("mark", "data-marks", tuple(drawn)))))
    return Document(ir1.width_pt, ir1.height_pt, root, symbols=tuple(symbols.values()))


def _facet_chrome(
    fig: Figure, panels: list[_Panel], u: Rect, ir1: ResolvedFigure, table: Table, faces: FaceSet, inset: _Insets,
    marks: Sequence[Sequence[Drawn]],
) -> tuple[tuple[Pos, Item], ...]:
    """Shared facet chrome: per-panel gridlines, shared EDGE axes (x under the
    bottom-row panels, y left of the left-col panels), per-panel facet headers
    (role='annotation'), and one shared colour legend with its title (role='legend'),
    skipped when there is no colour channel."""
    items: list[tuple[Pos, Item]] = []
    th, inter = ir1.theme, faces.regular
    x_spec, y_spec = fig.scales["x"], fig.scales["y"]
    x_title, y_title = ir1.x_title, ir1.y_title
    strip, box_color = _strip_and_box(fig.layout, th)
    if box_color:
        th = replace(th, axis_width_pt=_BOX_WIDTH, axis_gray=box_color)

    def boxes(name: str, panel: _Panel, inside: RGB | None, above: RGB | None, stroke: Stroke | None) -> None:
        c = panel.clip
        paths = tuple(
            (Pos(0.0, 0.0), _rect_path(c.x - inset.left, top, c.x + c.w + inset.right, bottom, 0.0, fill, stroke))
            for top, bottom, fill in ((c.y, c.y + c.h, inside), (c.y - inset.strip, c.y, above)) if fill or stroke)
        if paths:
            items.append((Pos(0.0, 0.0), Group("axis", f"{name}/{panel.value}", paths)))

    if inset.strip:
        inside = hex_rgb(fig.layout.panel_fill) if fig.layout.panel_fill else None
        for panel in panels:
            boxes("fill", panel, inside, strip, None)
        if x_title:
            box = replace(u, x=u.x - inset.left, w=u.w + inset.left + inset.right)
            y = ir1.height_pt - th.page_margin_pt - th.title_size_pt * 0.2
            title = guides._bottom_title(box, x_title, y, inter, th, "title")
            items.append((Pos(0., 0.), Group("axis", "facet-x-title", (title,))))
            x_title = ""

    # Gridlines (behind everything; visual only).
    y_lines = () if inset.right > inset.left else y_spec.ticks
    placed = []
    for panel in panels:
        clip = panel.clip
        x_scale = position_scale(x_spec, clip.x, clip.x + clip.w)
        y_scale = position_scale(y_spec, clip.y + clip.h, clip.y)
        minor = [list(map(scale, getattr(spec, "minor_ticks", None) or ()))
                 for scale, spec in ((x_scale, x_spec), (y_scale, y_spec))]
        placed.append((panel, list(map(x_scale, x_spec.ticks)), list(map(y_scale, y_spec.ticks)), minor))
        wide = replace(clip, x=clip.x - inset.left, w=clip.w + inset.left + inset.right) if box_color else clip
        items.append((Pos(0.0, 0.0), guides.build_gridlines(
            wide, placed[-1][1], map(y_scale, y_lines), th,
            id_suffix=panel.value)))
        if box_color:  # over the gridlines, which can lie on its edge
            boxes("frame", panel, None, None, Stroke(box_color, _BOX_WIDTH))

    if inset.strip and y_title:
        side = replace(u, x=u.x - inset.left)
        _, widest = guides._left_labels(side, zip(placed[0][2], y_spec.tick_labels), inter, th)
        title = guides._left_title(side, y_title, guides._left_title_x(side, th, widest), inter, th)
        items.append((Pos(0.0, 0.0), Group("axis", "facet-y-title", (title,))))
        y_title = ""

    # Shared edge axes: x under the bottom-most populated panel in each column,
    # including an incomplete final row, and y left of the left column.
    for panel, xs, ys, minor in placed:
        if panel.bottom:
            items.append((Pos(0.0, 0.0), guides.bottom_axis(
                panel.clip, zip(xs, x_spec.tick_labels), inter, th, x_title or None,
                axis_id=f"axis-x/{panel.value}", minor_positions=minor[0], label_role="label", title_role="title")))
        if panel.left:
            clip = replace(panel.clip, x=panel.clip.x - inset.left)
            items.append((Pos(0.0, 0.0), guides.left_axis(
                clip, zip(ys, y_spec.tick_labels), inter, th, y_title,
                suffix=f"/{panel.value}", minor_positions=minor[1])))

    header_size, weight = th.label_size_pt, _header_weight(fig.layout, th, faces)
    header_face = faces.at(weight)
    half_h = guides._half_x_height(header_size)
    header_items: list[tuple[Pos, Item]] = []
    for panel in panels:
        c = panel.clip
        gr = guides.ir_glyphrun(header_face, panel.value, header_size, "label", th.ink, weight=weight)
        w = measure_pt(header_face, panel.value, header_size)
        x = c.x + (c.w + inset.right - inset.left - w) / 2.0
        y = c.y - (inset.strip / 2.0 or _FS_HEADER_DY) + half_h
        header_items.append((Pos(x, y), gr))
    items.append((Pos(0.0, 0.0),
                  Group(role="annotation", id="facet-headers", items=tuple(header_items))))

    beside = replace(u, x=u.x - inset.left, w=u.w + inset.left + inset.right)
    items.extend((Pos(0.0, 0.0), group) for group in _legend(
        fig, ir1, marks, beside, inter, _header_height(th, inset)))
    return tuple(items)
