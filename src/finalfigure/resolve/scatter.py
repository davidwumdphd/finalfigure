"""The older drawing kept for a plain labeled scatter (``is_reference_scatter``)."""

from dataclasses import dataclass
from pathlib import Path

from finalfigure import guides
from finalfigure.fonts import FaceSet
from finalfigure.geom import Document, Group, Markers, Pos, Rect
from finalfigure.labels.place import Obstacle
from finalfigure.layout import PanelRequest, bottom_band, left_band, place_panel
from finalfigure.scales.autorange import Extreme, autorange
from finalfigure.scales.continuous import ContinuousScale
from finalfigure.scales.ticks import tick_texts
from finalfigure.spec.data import Table
from finalfigure.spec.nodes import Figure
from finalfigure.resolve.cartesian._layers import drawn_rows
from finalfigure.resolve.cartesian._marks import Plot, _cartesian_point, point_ink, outline_width
from finalfigure.resolve.direct_labels import _direct_label, direct_label_group
from finalfigure.resolve.pipeline import ResolvedFigure
from finalfigure.text import line_height, measure_pt

# Rough room for the axes and legend, used only to choose the range of each scale.
LEGEND_YAXIS_EST_INSET = 140.0
XAXIS_EST_INSET = 60.0


def _y_labels(y_scale: ContinuousScale, line_h: float, height: float) -> list[str]:
    """Labels to reserve room for: about one per three lines of a plot this high."""
    count = max(2, int(height / (line_h * 3.0)))
    return tick_texts(y_scale.nice(count).ticks(count))


@dataclass(frozen=True)
class _Scene:
    panel: Rect
    x_scale: ContinuousScale
    y_scale: ContinuousScale


def _place(ir1: ResolvedFigure, table: Table, inter: bytes, panel: PanelRequest | None) -> _Scene:
    """Fit the scales to the points, then place the plot beside its axes and legend.

    ``panel`` asks for one exact plot rectangle and receives the answer."""
    th = ir1.theme
    page_w, page_h = ir1.width_pt, ir1.height_pt
    margin = th.page_margin_pt
    layer = ir1.layers[0]

    rows = drawn_rows(layer, table, ir1.color) or range(table.n)
    # The estimated plot size is fixed. Only the chosen range depends on it, and changing
    # it changes the drawing.
    x_scale, y_scale = (
        ContinuousScale(domain=autorange(
            [Extreme(min(values), layer.r), Extreme(max(values), layer.r)], length)).nice(5)
        for column, length in (
            (table.column(layer.x_field).values, page_w - 2 * margin - LEGEND_YAXIS_EST_INSET),
            (table.column(layer.y_field).values, page_h - 2 * margin - XAXIS_EST_INSET),
        )
        for values in [[float(column[i]) for i in rows]]
    )

    legend_size = guides.legend_text_size(th)
    legend_w = legend_h = 0.0
    if orgs := ir1.sorted_orgs:
        legend_w = (th.swatch_pt + th.legend_text_gap_pt
                    + max(measure_pt(inter, org, legend_size) for org in orgs) + th.legend_gap_pt)
        legend_h = len(orgs) * (line_height(inter, legend_size) + th.legend_row_extra_pt)
    line_h = line_height(inter, th.label_size_pt)
    # The first and last x labels are centered on the plot's edges. Half of each may use the margin.
    labels = tick_texts(x_scale.ticks(5))
    first, last = (measure_pt(inter, label, th.label_size_pt) / 2.0 - margin for label in (labels[0], labels[-1]))
    plot = place_panel(
        page_w, page_h, margin,
        lambda height: max(first, left_band(inter, _y_labels(y_scale, line_h, height), th)),
        right=max(last, legend_w), top=0.0, bottom=bottom_band(inter, (), th), legend_h=legend_h, request=panel,
    )
    return _Scene(
        plot, x_scale.with_range((plot.x, plot.x + plot.w)), y_scale.with_range((plot.y + plot.h, plot.y)))


def _labels(
    fig: Figure, ir1: ResolvedFigure, table: Table,
    scene: _Scene, inter: bytes, root: Path,
) -> Group:
    label = _direct_label(fig)
    if label is None:
        return Group(role="annotation", id="labels", items=())
    th, layer = ir1.theme, ir1.layers[0]
    groups = table.column(layer.color_field).values if layer.color_field else (None,) * table.n
    points = {
        key: (scene.x_scale(float(x)), scene.y_scale(float(y)))
        for key, x, y, group in zip(
            table.keys, table.column(layer.x_field).values, table.column(layer.y_field).values,
            groups, strict=True,
        )
        if group != ""  # a skipped row draws no point
    }
    # Small points keep the clearance of the theme's own size, which approved drawings rely on.
    radius = max(th.marker_r, layer.r) + outline_width(layer, th) / 2.0 + th.mark_padding_pt
    obstacles = tuple(Obstacle(x, y, radius) for x, y in points.values())
    return direct_label_group(fig, label, points, obstacles, table, scene.panel, inter, th, root)


def _lower_points(ir1: ResolvedFigure, table: Table, scene: _Scene) -> Group:
    """One Markers batch per colour level, positions sorted so row order cannot show."""
    layer = ir1.layers[0]
    rows = list(zip(
        map(str, table.column(layer.color_field).values),
        (scene.x_scale(float(v)) for v in table.column(layer.x_field).values),
        (scene.y_scale(float(v)) for v in table.column(layer.y_field).values),
        strict=True,
    ))
    return Group(role="mark", id="series", items=tuple(
        (Pos(0.0, 0.0), Markers(
            symbol_id=f"dot-{i}", positions=tuple(sorted((x, y) for o, x, y in rows if o == org)),
        ))
        for i, org in enumerate(ir1.sorted_orgs)
    ))


def _resolve_scatter(
    fig: Figure, ir1: ResolvedFigure, table: Table, faces: FaceSet, root: Path, panel: PanelRequest | None,
) -> Document:
    th, layer, inter = ir1.theme, ir1.layers[0], faces.regular
    scene = _place(ir1, table, inter, panel)
    plot = scene.panel
    groups = [
        guides.build_x_axis(plot, scene.x_scale, inter, th, ir1.x_title),
        guides.build_y_axis(plot, scene.y_scale, inter, th, ir1.y_title),
    ]
    legend = []
    if ir1.sorted_orgs:
        groups.append(_lower_points(ir1, table, scene))
        inks = {org: point_ink(layer, th, ir1.color[org], layer.r) for org in ir1.sorted_orgs}
        symbols = tuple(guides.dot_symbol(f"dot-{i}", layer.r, *ink) for i, ink in enumerate(inks.values()))
        legend.append(guides.build_legend(
            Pos(plot.x + plot.w + th.legend_gap_pt, plot.y),
            {org: guides.Swatch("circle", fill, stroke=stroke) for org, (fill, stroke) in inks.items()}, inter, th))
    else:
        drawing = Plot(ir1, plot, lambda v: scene.x_scale(float(v)), lambda v: scene.y_scale(float(v)), faces)
        groups.append(_cartesian_point(layer, table, drawing))
        symbols = tuple(drawing.symbols.values())
    groups += [_labels(fig, ir1, table, scene, inter, root), *legend]
    items = tuple((Pos(0.0, 0.0), group) for group in groups)
    return Document(ir1.width_pt, ir1.height_pt, Group("root", "root", items), symbols=symbols)
