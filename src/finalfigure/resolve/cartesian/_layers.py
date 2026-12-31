"""The shared layer colour/coverage policy for every cartesian mark.

The one out-of-domain / disjoint-row policy that line, point, and segment marks
share.
"""

from collections.abc import Iterable, Sequence
from itertools import pairwise

from finalfigure.geom import RGB
from finalfigure.resolve.pipeline import ResolvedFigure, ResolvedLayer
from finalfigure.spec.data import Table
from finalfigure.theme import hex_rgb

EDGE_PT = 1e-6  # how far past the end of an axis still counts as on it


def bar_sides(layer: ResolvedLayer, table: Table, rows: Iterable[int]) -> dict[int, bool]:
    """Whether each bar points up, or right. One of no length points as the others
    of its color do, or without colors as the others in its category do."""
    value, category = (layer.x_field, layer.y_field) if layer.orient == "h" else (layer.y_field, layer.x_field)
    values, groups = table.column(value).values, table.column(layer.color_field or category).values
    lengths = {i: float(values[i]) - layer.baseline for i in rows}
    down = {groups[i] for i, length in lengths.items() if length < 0}
    return {i: length > 0 or length == 0 and groups[i] not in down for i, length in lengths.items()}


def stepped(points: Sequence[tuple[float, float]], *, backward: bool = False) -> list[tuple[float, float]]:
    """The corners of a line that holds each value until the next x. ``points`` run from left
    to right, and ``backward`` says that the axis runs the other way."""
    if backward:
        return stepped(points[::-1])[::-1]
    corners = list(points[:1])
    for (_, y), (x, below) in pairwise(points):
        corners += [(x, y), (x, below)] if y != below else [(x, y)]
    return corners


def drawn_rows(layer: ResolvedLayer, table: Table, color: dict) -> list[int]:
    """The rows this layer draws, by the rule in ``_layer_series_context``. ``color`` holds
    the figure's groups."""
    if layer.color_field is None:
        return list(range(table.n))
    groups = [str(value) for value in table.column(layer.color_field).values]
    shared = any(group in color for group in groups)
    return [i for i, group in enumerate(groups) if group and (group in color or not shared)]


def _layer_series_context(
    layer: ResolvedLayer, table: Table, ir1: ResolvedFigure, constant: str,
) -> tuple[tuple[str, ...], dict[str, RGB], bool]:
    """The groups a layer draws, their colors, and whether they are the layer's own.

    A layer that shares any group with the figure uses the figure's order and colors, and
    skips other rows. A layer that shares none draws its own groups, sorted, in its constant
    color. Without a color column, all rows form one group. A blank group is never drawn.
    """
    fallback = hex_rgb(constant) if constant else ir1.theme.ink
    if layer.color_field is None:
        return ("series",), {"series": fallback}, True
    own = sorted({str(value) for value in table.column(layer.color_field).values} - {""})
    if not own or any(level in ir1.color for level in own):
        return ir1.sorted_orgs, ir1.color, False
    return tuple(own), dict.fromkeys(own, fallback), True


def paths(layer: ResolvedLayer, table: Table) -> tuple[str, ...]:
    """The path each row belongs to. Lines and areas are split into several."""
    split = layer.detail_field or layer.color_field
    return tuple(map(str, table.column(split).values)) if split and layer.mark_kind in ("line", "area") else ("",) * table.n

