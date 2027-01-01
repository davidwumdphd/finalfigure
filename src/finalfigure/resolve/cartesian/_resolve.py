"""The generic field-driven cartesian (XY) resolver entrypoint.

Composes the scale closures (``._scales``), mark lowerings + registry
(``._marks``), and the legend/axis/grid chrome (``._chrome``) into one Document.
"""

import math
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from functools import partial
from itertools import batched, compress
from operator import sub
from pathlib import Path as FilePath

from finalfigure import guides
from finalfigure.fonts import FaceSet
from finalfigure.geom import (
    Document,
    Group,
    Markers,
    Path,
    Pos,
    RGB,
    Rect,
    Stroke,
    _placed_items,
)
from finalfigure.ink import path_ink
from finalfigure.layout import PanelRequest
from finalfigure.resolve.clearance import (
    _authored_domain_axes,
    _validate_inferred_mark_clearance,
)
from finalfigure.resolve.pipeline import (
    ResolvedFigure,
    ResolvedLayer,
    _declared_frame_answer,
)
from finalfigure.resolve.style import axis_theme
from finalfigure.scales.band import BandScale as RuntimeBandScale
from finalfigure.scales.calendar import day_text
from finalfigure.scales.color import SequentialColorScale
from finalfigure.spec.data import Table
from finalfigure.spec.nodes import BandScale, BoxStats, DirectLabel, Figure, LinearScale
from finalfigure.spec.nodes import LogScale as LogScaleSpec
from finalfigure.spec.nodes import SequentialScale as SequentialScaleSpec
from finalfigure.spec.nodes import TemporalScale
from finalfigure.theme import ResolvedTheme

from ._annotations import (
    _direct_label_group,
    _position_text_annotations,
    _validate_direct_label,
)
from ._checks import (
    can_crop, check_alone, check_bars, check_brackets, check_covered, check_hidden, check_positions, check_text,
)
from ._chrome import (
    _LEGEND_GRID_BELOW_DY,
    _LEGEND_GRID_DY,
    _LEGEND_GRID_LABEL_PT,
    _axes_suppressed,
    _grid_control,
    _label_angle,
    _legend_levels,
    _legend_orient,
    _legend_suppressed,
    _legend_theme,
    _legend_title,
    _legend_title_size,
    _option,
    _reject_undrawn_ticks,
    _tick_theme,
    _x_label_flush,
    _y_axis_theme,
)
from ._arrange import arrange, set_apart
from ._infer import (
    axis_places,
    axis_spec,
    bar_unit,
    LEGEND_DX,
    LEGEND_ROW_DY,
    LEGEND_TITLE_DY,
    _numbers,
    infer,
    legend_row,
    needs_inference,
    overhang,
    position_columns,
)
from ._layers import EDGE_PT
from ._marks import CARTESIAN_MARKS, Backdrop, Drawn, Plot, _cartesian_color_point, bar_outline, point_ink, shows
from ._risk import risk_table
from ._scales import Axis, _x_scale_and_ticks, _y_scale_and_ticks, check_scale, runs_backward



@dataclass(frozen=True)
class _CartesianPlan:
    fig: Figure
    ir1: ResolvedFigure
    panel: Rect
    inferred: bool
    framed: bool
    authored_axes: tuple[bool, bool]
    direct_label: DirectLabel | None
    transformed: bool


def _plan_cartesian(
    fig: Figure, ir1: ResolvedFigure, table: Table, faces: FaceSet,
    panel_request: PanelRequest | None,
) -> _CartesianPlan:
    color = fig.scales.get("color")
    if isinstance(color, SequentialScaleSpec):
        point = ir1.layers[0]
        if len(ir1.layers) != 1 or point.mark_kind != "point" or point.color_field is None or point.fill:
            raise ValueError("a sequential color scale needs exactly one point layer, with a color column and no fill")
        if _option(fig, "legend", "", "values") or _legend_orient(fig) not in ("", "right"):
            raise ValueError("a color bar cannot use legend values or orient; set the ticks of ff.sequential instead")
        check_scale(color, "color")
        rows = point.rows(table)
        _numbers(rows.column(point.color_field), range(rows.n), "color")
    if any(not math.isfinite(value) or value < 0.0 for value in _grid_control(fig)[2]):
        raise ValueError("grid dash values must be finite and not negative")
    if isinstance(fig.scales.get("x"), BandScale) and any(
        isinstance(t, BoxStats) for layer in fig.layers for t in layer.transforms
    ):
        raise ValueError("sina() and boxplot() place their groups at 0, 1, 2 on their own x scale; remove the band x scale")
    label = _validate_direct_label(fig, table)
    ir1 = arrange(fig, ir1, table, partial(axis_places, fig, ir1, table), partial(axis_spec, fig, ir1, table))
    if any(layer.text_field for layer in ir1.layers):
        ir1, _, _ = position_columns(ir1, table, faces)
    # The completed figure carries inferred values too, so note what the author set.
    inferred, authored = needs_inference(fig), _authored_domain_axes(fig)
    framed = fig.layout is not None
    fig, panel = infer(fig, ir1, table, faces, panel_request)
    if panel_request is not None and framed:
        panel = _declared_frame_answer(
            panel_request, panel, ir1.theme.page_margin_pt, ir1.width_pt, ir1.height_pt
        )
    return _CartesianPlan(
        fig, ir1, panel, inferred, framed, authored, label,
        transformed=any(layer.transforms for layer in fig.layers),
    )


def _key_by_category(
    plan: _CartesianPlan, table: Table, x_band: RuntimeBandScale | None, y_band: RuntimeBandScale | None,
) -> tuple[_CartesianPlan, Table]:
    """Key unkeyed rows by the category of the first bar or point layer that draws them."""
    pairs = list(zip(plan.fig.layers, plan.ir1.layers, strict=True))
    if not plan.inferred and len(pairs) > 1:
        return plan, table
    for authored, layer in pairs:
        horizontal = y_band is not None and (layer.mark_kind != "bar" or layer.orient == "h")
        if (layer.mark_kind not in ("bar", "point") or layer.table is not None
                or (y_band if horizontal else x_band) is None):
            continue
        parts = [layer.y_field if horizontal else layer.x_field, layer.dodge_field]
        names = tuple(map("/".join, zip(*(map(str, table.column(name).values) for name in parts if name))))
        if authored.key is not None or len(set(names)) < len(names):
            break
        # A layer that names its own key column keeps it.
        layers = tuple(replace(layer, table=table)
                       if authored.key and layer.table is None and (layer.x_field or layer.text_field) else layer
                       for authored, layer in pairs)
        return replace(plan, ir1=replace(plan.ir1, layers=layers)), replace(table, keys=names)
    return plan, table


def _swatch(layer: ResolvedLayer, theme: ResolvedTheme, name: str, color: RGB) -> guides.Swatch:
    """One group's symbol in the legend, as the layer draws it."""
    if layer.mark_kind == "line":
        return guides.Swatch("line", color, dash=layer.dash)
    if layer.mark_kind != "point":
        hollow = layer.fill_opacity == 0 and layer.mark_kind in ("bar", "rect_xy")
        return guides.Swatch("", None, stroke=Stroke(color, 1.0)) if hollow else guides.Swatch("", color)
    fill, stroke = point_ink(layer, theme, color, dict(layer.series_r).get(name, layer.r))
    return guides.Swatch("circle", fill, layer.shape, stroke)


def _colored_outline(layer: ResolvedLayer) -> bool:
    """Whether every group of the layer looks alike, as hollow points with one outline color do."""
    return bool(layer.mark_kind == "point" and layer.hollow and layer.stroke_color)


def _legend(
    fig: Figure, ir1: ResolvedFigure, marks: Sequence[Sequence[Drawn]], panel: Rect, inter: bytes, above: float,
    *, right: float = 0.0,
) -> tuple[Group, ...]:
    """The legend beside ``panel``, or in a row that leaves ``above`` free over it. ``marks``
    holds what each layer draws."""
    colored = [(lyr, own) for lyr, own in zip(ir1.layers, marks, strict=True) if lyr.color_field is not None]
    if not colored:
        return ()
    th = ir1.theme
    orient = _legend_orient(fig)
    if _legend_suppressed(fig):
        return ()
    names = _legend_levels(fig, ir1)
    th = _legend_theme(fig, th)
    # Each group looks like the layer that draws it: its points, or its lines when only those
    # tell the groups apart.
    colored.sort(key=lambda own: (
        _colored_outline(own[0]), {"point": 0, "line": 1}.get(own[0].mark_kind, 2), not own[0].dash))
    ranked = [lyr for lyr, _ in colored]
    # A bar or slice of zero is a value, so its group counts as shown.
    drawn = [(lyr, {group for _, group, mark in own if lyr.mark_kind not in ("line", "area", "segment") or shows(mark)})
             for lyr, own in colored]
    given = {group for _, own in colored for _, group, _ in own}
    if missing := given.intersection(names) - set().union(*(groups for _, groups in drawn)):
        raise ValueError(f"the legend names {min(missing)!r}, but its only mark does not show: a line or area of one "
                         "value, an area with no height, or an interval with no length or cap; add ff.point()")
    choices = []
    for first in dict.fromkeys(lyr.mark_kind for lyr in ranked):
        order = sorted(drawn, key=lambda own: (_colored_outline(own[0]), own[0].mark_kind != first))
        choices.append({name: next((lyr for lyr, groups in order if name in groups), ranked[0]) for name in names})
    by = max(choices, key=lambda by: len({_swatch(by[name], th, name, ir1.color[name]) for name in names}))
    alike = Counter(id(by[name]) for name in names if _colored_outline(by[name]))
    if any(count > 1 for count in alike.values()):
        raise ValueError("the legend would show colors that the hollow points do not have; remove "
                         "stroke_color, or hide the legend with guide(legend='none')")
    swatches = {name: _swatch(by[name], th, name, ir1.color[name]) for name in names}
    if orient.endswith("-grid"):
        below = orient == "bottom-grid"
        legend = guides.build_legend_grid(
            panel, swatches, inter, ir1.theme,
            size_pt=guides.legend_text_size(ir1.theme, fallback=_LEGEND_GRID_LABEL_PT),
            n_cols=len(names) if below else (len(names) + 1) // 2,
            top_y=(panel.y + panel.h + _LEGEND_GRID_BELOW_DY if below
                   else panel.y - _LEGEND_GRID_DY),
        )
        return (legend,)

    title_size = _legend_title_size(fig, guides.legend_text_size(th))
    row = legend_row(fig, ir1, inter)
    if row:
        title, width = row
        margin = th.page_margin_pt
        # Centered over the plot, but never past the margins of the page.
        left = max(margin, min(panel.x + (panel.w - width) / 2.0, ir1.width_pt - margin - width))
        top = panel.y - above - LEGEND_ROW_DY
        pos = Pos(left, top + guides._ascent(inter, title_size) * 0.85)
        if title:
            left += guides.measure_pt(inter, title, title_size) + guides.LEGEND_ENTRY_GAP
    else:
        title = _legend_title(fig, ir1.color_field)
        left, top = panel.x + panel.w + right + LEGEND_DX, panel.y
        pos = Pos(left, top - LEGEND_TITLE_DY)
    legend = guides.build_legend(Pos(left, top), swatches, inter, th, row=bool(row))
    if not title:
        return (legend,)
    label = guides.ir_glyphrun(inter, title, title_size, "label", th.ink)
    return legend, Group(role="legend", id="legend-title", items=((pos, label),))


def _draw_layers(
    plan: _CartesianPlan, table: Table, plot: Plot,
) -> tuple[list[Group], tuple[Group, ...]]:
    fig, ir1, panel = plan.fig, plan.ir1, plan.panel
    inter = plot.faces.regular
    color = fig.scales.get("color")
    if not isinstance(color, SequentialScaleSpec):
        marks = draw_marks(table, plot)
        _, above, right = overhang(fig, ir1, table, plot.faces, panel)
        return marks, _legend(fig, ir1, plot.drawn, panel, inter, above, right=right)

    layer = ir1.layers[0]
    scale = SequentialColorScale.from_hex(color.domain, color.range_)
    group = _cartesian_color_point(layer, layer.rows(table), plot, scale)
    if _legend_suppressed(fig):
        return [group], ()
    rect = Rect(panel.x + panel.w + LEGEND_DX, panel.y, guides._COLORBAR_WIDTH, panel.h)
    legend_theme = _legend_theme(fig, ir1.theme)
    bar = guides.build_colorbar(
        rect, scale, color.ticks, color.tick_labels,
        _legend_title(fig, layer.color_field or ""), inter, legend_theme,
        title_size=_legend_title_size(fig, guides.legend_text_size(legend_theme)),
    )
    return [group], (bar,)


def draw_marks(table: Table, plot: Plot) -> list[Group]:
    """One group per layer, in the order they are drawn."""
    marks = []
    plot.drawn.clear()
    plot = replace(plot, behind=Backdrop())
    for layer in plot.ir1.layers:
        plot.drawn.append([])
        marks.append(CARTESIAN_MARKS[layer.mark_kind](layer, layer.rows(table), plot))
        plot.behind.add(layer, plot.drawn[-1])
    check_alone(plot.ir1.layers, plot.drawn)
    check_bars(plot.ir1.layers, plot.drawn, table, plot.x, plot.y)
    return marks


def _draw_axes(
    plan: _CartesianPlan, x_axis: Axis, y_axis: Axis, inter: bytes,
) -> tuple[Group, Group]:
    fig, ir1, panel = plan.fig, plan.ir1, plan.panel
    x_scale, x_ticks, x_labels, x_band = x_axis
    y_scale, y_ticks, y_labels, y_band = y_axis

    def minor(channel: str, scale: Callable[[object], float]) -> list[float]:
        spec = fig.scales[channel]
        return [scale(v) for v in spec.minor_ticks or ()] if isinstance(spec, LogScaleSpec) else []

    angle = _label_angle(fig, "x")
    if (angle and (x_band is None or not -90.0 <= angle <= 0.0)) or _label_angle(fig, "y"):
        raise ValueError("label_angle turns category labels on the x axis only, from -90 to 0 degrees")

    th = ir1.theme
    base = th if plan.transformed else axis_theme(th)
    x_theme = _tick_theme(fig, base, "x")
    y_theme = _y_axis_theme(fig, base)
    # A category axis without the default frame has no title unless one is set.
    set_title = {channel: _option(fig, "axis", channel, "title", "") for channel in ("x", "y")}
    if _axes_suppressed(fig):
        axis_x, axis_y = Group(role="axis", id="axis-x", items=()), Group(role="axis", id="axis-y", items=())
    else:
        if x_band is not None and angle:
            dy = (x_theme.tick_len_pt + x_theme.tick_gap_pt + guides._vega_alphabetic_baseline(x_theme.label_size_pt)
                  if x_theme.show_ticks else 9.0)
            axis_x = guides.build_rotated_band_x_axis(
                panel, x_band, inter, x_theme, label_angle=angle, label_dy=dy,
                title=ir1.x_title if plan.inferred else set_title["x"],
            )
        else:
            axis_x = guides.bottom_axis(
                panel, zip(x_ticks, x_labels), inter, x_theme, ir1.x_title or None,
                minor_positions=minor("x", x_scale),
                label_flush=_x_label_flush(fig),
            )
        framed_rows = y_band is not None and not plan.inferred
        axis_y = guides.left_axis(
            panel, zip(y_ticks, y_labels), inter, y_theme,
            set_title["y"] if framed_rows else ir1.y_title, suffix="/cartesian" if y_band is None else "",
            category_rows=y_band is not None,
            minor_positions=minor("y", y_scale),
        )
    _reject_undrawn_ticks(fig, "x", axis_x)
    _reject_undrawn_ticks(fig, "y", axis_y)
    return axis_x, axis_y


def _baseline_overflow(
    plan: _CartesianPlan, x_scale: Callable[[object], float], y_scale: Callable[[object], float],
) -> tuple[float, float, float, float]:
    # One-sided bars may put the baseline on the value-axis boundary. Allow
    # only the portion of the half stroke that protrudes past that boundary.
    panel = plan.panel
    bars = [layer for layer in plan.ir1.layers if layer.mark_kind == "bar"]
    half_stroke = max((bar_outline(layer, plan.ir1.theme) for layer in bars), default=0.0) / 2.0

    def overhang(inset: float) -> float:
        return max(0.0, half_stroke - max(0.0, inset)) if -1e-9 <= inset <= half_stroke + 1e-9 else 0.0

    left = top = right = bottom = 0.0
    for layer in bars:
        if layer.orient == "h":
            x = x_scale(layer.baseline)
            left, right = max(left, overhang(x - panel.x)), max(right, overhang(panel.x + panel.w - x))
        else:
            y = y_scale(layer.baseline)
            top, bottom = max(top, overhang(y - panel.y)), max(bottom, overhang(panel.y + panel.h - y))
    return left, top, right, bottom


def _clip_layer(group: Group, plot: Plot, kind: str, crop: tuple[bool, bool]) -> Group:
    """Crop a layer that leaves the range of an axis, if ``crop`` allows it for x or for y, but
    keep whole a point, or the cap of an interval, on the end of it."""
    panel = plot.panel

    def inside(point: Sequence[float], margin: float = -1e-9) -> bool:
        x, y = point
        return (panel.x + margin <= x <= panel.x + panel.w - margin
                and panel.y + margin <= y <= panel.y + panel.h - margin)

    leaves = on_the_end = False
    for item, *_ in _placed_items(group):
        if isinstance(item, Path):
            ends = item.points[:4] if kind == "segment" else item.points
            leaves = leaves or not all(map(inside, batched(ends, 2)))
            for channel, cropped, low, size, places in (
                ("x", crop[0], panel.x, panel.w, ends[::2]), ("y", crop[1], panel.y, panel.h, ends[1::2]),
            ):
                if not cropped and not low - EDGE_PT <= min(places) <= max(places) <= low + size + EDGE_PT:
                    raise ValueError(f"the {kind} layer reaches past the end of the {channel} axis; set a wider {channel} range")
        elif isinstance(item, Markers):
            ink = path_ink(plot.symbols[item.symbol_id].path)
            reach = max(-ink.x0, -ink.y0, ink.x1, ink.y1)
            leaves = leaves or not all(map(inside, item.positions))
            on_the_end = on_the_end or any(inside(at) and not inside(at, reach) for at in item.positions)
    if not leaves:
        return group
    if not on_the_end:
        return replace(group, clip=panel)

    def split(series: Group) -> Group:
        (at, points), = series.items
        kept = [inside(point) for point in points.positions]
        if all(kept):
            return series
        cropped = Group("mark", series.id, ((at, _pick(points, [not keep for keep in kept])),), clip=panel)
        return replace(series, items=((at, _pick(points, kept)), (at, cropped)))

    return replace(group, items=tuple((at, split(series)) for at, series in group.items))


def _pick(markers: Markers, wanted: list[bool]) -> Markers:
    return replace(markers, positions=tuple(compress(markers.positions, wanted)),
                   keys=tuple(compress(markers.keys, wanted)))


def _resolve_cartesian(
    fig: Figure, ir1: ResolvedFigure, table: Table, faces: FaceSet, *,
    panel_request: PanelRequest | None = None, resource_root: FilePath = FilePath("."),
) -> Document:
    plan = _plan_cartesian(fig, ir1, table, faces, panel_request)
    fig, ir1, panel, inter = plan.fig, plan.ir1, plan.panel, faces.regular
    x_axis = _x_scale_and_ticks(fig, panel)
    y_axis = _y_scale_and_ticks(fig, panel)
    x_scale, x_ticks, _, x_band = x_axis
    y_scale, y_ticks, _, y_band = y_axis
    crop = plan.framed and plan.authored_axes[0], plan.framed and plan.authored_axes[1]
    for layer in ir1.layers:
        check_positions(layer, layer.rows(table), ir1.color, panel, x_scale, y_scale, crop=crop)
    plan, table = _key_by_category(plan, table, x_band, y_band)
    width = 0.0
    if x_band is None and y_band is None and any(layer.mark_kind == "bar" and not layer.bar_size for layer in ir1.layers):
        ends = map(day_text, (1.0, 2.0)) if isinstance(fig.scales["x"], TemporalScale) else (0.0, 1.0)
        width = bar_unit(plan.ir1, table, fig.scales["x"]) * abs(sub(*map(x_scale, ends)))
    named = isinstance(fig.scales["x"], LinearScale) and fig.scales["x"].named
    ir1 = set_apart(plan.ir1, table, x_scale, y_scale, x_band, y_band, width, panel, x_ticks if named else ())
    plan = replace(plan, ir1=ir1)

    suppress, color, dash = _grid_control(fig)
    grid = guides.build_gridlines(
        panel,
        [] if "x" in suppress or (x_band is not None and plan.inferred) else x_ticks,
        [] if "y" in suppress or y_band is not None else y_ticks,
        ir1.theme, id_suffix="cartesian", color=color, dash=dash,
    )
    plot = Plot(ir1, panel, x_scale, y_scale, faces, backward=runs_backward(fig.scales["x"]))
    marks, legends = _draw_layers(plan, table, plot)
    symbols = tuple(plot.symbols.values())
    if ir1.theme.clip_marks:
        for i, layer in enumerate(ir1.layers):
            if layer.mark_kind not in ("text", "sig_bracket"):
                marks[i] = _clip_layer(marks[i], plot, layer.mark_kind, tuple(map(min, crop, can_crop(layer))))
    axes = (*_draw_axes(plan, x_axis, y_axis, inter), *risk_table(fig, ir1, table, panel, x_scale, inter))
    if not plan.transformed:
        marks = _position_text_annotations(fig, plot, marks, resource_root)
        if plan.direct_label is not None:
            marks.append(_direct_label_group(fig, plan.direct_label, plot, table, marks, resource_root))
    check_hidden(ir1.layers, marks, plot.drawn, plot.symbols, faces)  # with labels where a person put them

    if plan.inferred:
        text = [group for layer, group in zip(ir1.layers, marks) if layer.mark_kind in ("text", "sig_bracket")]
        categories = {axis.id: {line for level in band.levels for line in level.split("\n")}
                      for axis, band in zip(axes, (x_band, y_band)) if band is not None}
        check_text([*axes, *legends, *text], faces, categories)
        shapes = [group for group in marks if not any(group is label for label in text)]
        check_covered(shapes, [*axes, *legends], symbols, faces)
    panel_group = Group(role="panel", id="panel", clip=panel)
    groups = (grid, panel_group, *axes, *marks, *legends)
    root = Group(role="root", id="root", items=tuple((Pos(0.0, 0.0), g) for g in groups))
    doc = Document(width_pt=ir1.width_pt, height_pt=ir1.height_pt, root=root, symbols=symbols)
    brackets = [(layer.mark_key, group) for layer, group in zip(ir1.layers, marks) if layer.physical_bracket]
    if brackets:
        check_brackets(brackets, groups, faces)
    if plan.inferred:
        authored_x, authored_y = plan.authored_axes
        # Offset brackets may extend into the margin, subject to text and page checks.
        checked = doc
        if brackets:
            outside = {id(group) for _, group in brackets}
            items = tuple((pos, group) for pos, group in root.items if id(group) not in outside)
            checked = replace(doc, root=replace(root, items=items))
        _validate_inferred_mark_clearance(
            checked, check_x=not authored_x, check_y=not authored_y,
            allowed_overflow=_baseline_overflow(plan, x_scale, y_scale),
        )
    return doc
