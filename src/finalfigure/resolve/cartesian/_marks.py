"""How each mark becomes positioned shapes. ``CARTESIAN_MARKS`` maps a mark's name to its
drawing function; all of them take the same arguments."""

import hashlib
import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import astuple, dataclass, field, replace
from functools import cached_property
from itertools import chain, pairwise
from typing import NamedTuple

from finalfigure import guides
from finalfigure.fonts import FaceSet
from finalfigure.geom import (
    Group,
    Markers,
    Path as IRPath,
    Pos,
    Rect,
    RGB,
    Stroke,
    Symbol,
    Transform,
)
from finalfigure.ink import path_ink
from finalfigure.resolve.pipeline import ResolvedFigure, ResolvedLayer
from finalfigure.scales.color import SequentialColorScale
from finalfigure.spec.data import Table
from finalfigure.theme import ResolvedTheme, hex_rgb

from ._layers import _layer_series_context, drawn_rows, stepped

Position = Callable[[object], float]
_OUTLINE_PT = 1.0
_MIN_OUTLINED_R = 2.0  # a theme's outline would hide the color of smaller points
_AREA_FILL = "#4c78a8"
SEEN_PT = 0.05  # the smallest mark that shows
_EDGE_PT = 0.5  # the edge of a mark on its own color
_ALIKE = 0.3  # how far apart two colors are, as RGB from 0 to 1, before one shows on the other
_PALE = 0.1  # the same on white and pale colors, where the eye sees smaller steps
_LIGHT = 0.65  # a white edge hardly shows on anything lighter
_DARK = 0.07  # the luminance below which no color shows on another, such as black on navy


class Drawn(NamedTuple):
    """One mark on the page: its key, the group it is of, and its shape."""

    key: str
    group: str
    mark: IRPath | Markers


class Shape:
    """A filled shape that later marks may lie on."""

    def __init__(self, path: IRPath) -> None:
        self.fill, self.opacity = path.fill, 1.0 if path.fill_opacity is None else path.fill_opacity
        self.xs, self.ys = path.points[::2], path.points[1::2]
        self.x0, self.x1, self.y0, self.y1 = min(self.xs), max(self.xs), min(self.ys), max(self.ys)

    def boxes(self, x: float, y: float) -> bool:
        return self.x0 < x < self.x1 and self.y0 < y < self.y1

    def over(self, below: RGB) -> RGB:
        """The color seen where the shape lies on another color."""
        return RGB(*(a * self.opacity + b * (1.0 - self.opacity) for a, b in zip(astuple(self.fill), astuple(below))))

    @cached_property
    def _rows(self) -> dict[int, list[tuple[float, float, float, float]]]:
        """The sides of the shape by the points of height they pass, so that few are looked at for one place."""
        rows = defaultdict(list)
        for (a, b), (c, d) in pairwise(zip((*self.xs, self.xs[0]), (*self.ys, self.ys[0]), strict=True)):
            for row in range(math.floor(min(b, d)), math.floor(max(b, d)) + 1):
                rows[row].append((a, b, c, d))
        return rows

    def holds(self, x: float, y: float) -> bool:
        """Whether a line from the place crosses the outline an odd number of times."""
        return self.boxes(x, y) and sum(
            (b > y) != (d > y) and x < a + (y - b) * (c - a) / (d - b)
            for a, b, c, d in self._rows[math.floor(y)]) % 2 == 1


class Backdrop:
    """What is on the page so far, to tell whether the next mark shows on it."""

    def __init__(self) -> None:
        self._shapes: list[Shape] = []
        self._others: list[IRPath | Markers] = []

    def add(self, layer: ResolvedLayer, drawn: Iterable[Drawn]) -> None:
        for _, _, mark in drawn:
            if layer.mark_kind in ("bar", "rect_xy", "area"):
                self._shapes.append(Shape(mark))
            else:
                self._others.append(mark)

    def blends(self, color: RGB, marks: Iterable[Sequence[tuple[float, float]]],
               symbols: dict[str, Symbol] | None = None) -> bool:
        """Whether any of the marks would not show: each of its places is on a shape of about its own
        color. With ``symbols``, the white page counts as one. White lines and dots there are often
        meant, as a gap between marks or to cover what is behind them."""
        like = [shape for shape in self._shapes if _alike(color, shape.fill) or _alike(color, shape.over(guides.WHITE))]
        page = symbols is not None and _alike(color, guides.WHITE)
        return bool(like or page) and any(all(
            (any(shape.boxes(x, y) for shape in like) or page and not self._on_a_mark(x, y, symbols))
            and _alike(color, self._seen_at(x, y)) for x, y in places) for places in marks)

    def _seen_at(self, x: float, y: float) -> RGB:
        """The color of the page at a place, through any see-through shapes."""
        color, found = guides.WHITE, []
        for shape in reversed(self._shapes):
            if shape.holds(x, y):
                found.append(shape)
                if shape.opacity == 1.0:
                    break
        for shape in reversed(found):
            color = shape.over(color)
        return color

    def _on_a_mark(self, x: float, y: float, symbols: dict[str, Symbol]) -> bool:
        """Whether a dot, a slice of a pie or a line lies under a place. White text in a dot, or a
        white dot over the middle of a pie, is meant to be there."""
        for mark in self._others:
            if isinstance(mark, IRPath) and mark.fill is None and mark.stroke and set(mark.verbs) <= {"M", "L"}:
                if _on_line(mark, x, y):
                    return True
                continue
            box, spots = (path_ink(symbols[mark.symbol_id].path), mark.positions) if isinstance(mark, Markers) else (
                path_ink(mark), ((0.0, 0.0),))
            if any(box.x0 < x - a < box.x1 and box.y0 < y - b < box.y1 for a, b in spots):
                return True
        return False


def _on_line(line: IRPath, x: float, y: float) -> bool:
    """A point must fall between the ends of a segment and within half a stroke of it."""
    vertices = zip(line.verbs, line.points[::2], line.points[1::2], strict=True)
    for (_, a, b), (verb, c, d) in pairwise(vertices):
        dx, dy = c - a, d - b
        if verb != "L" or not (length := math.hypot(dx, dy)):
            continue
        along = (x - a) * dx + (y - b) * dy
        across = (x - a) * dy - (y - b) * dx
        if 0 <= along <= length * length and abs(across) <= line.stroke.width * length / 2:
            return True
    return False


def solid(mark: IRPath | Markers) -> bool:
    return isinstance(mark, IRPath) and mark.fill is not None and mark.fill_opacity in (None, 1.0)


def _light(color: RGB) -> float:
    """How light a color looks, from 0 for black to 1 for white."""
    return 0.2126 * color.r ** 2.2 + 0.7152 * color.g ** 2.2 + 0.0722 * color.b ** 2.2


def _alike(color: RGB, ground: RGB) -> bool:
    """Whether a color hardly shows on another."""
    pale = math.dist(astuple(ground), astuple(guides.WHITE)) < _ALIKE
    return (math.dist(astuple(color), astuple(ground)) < (_PALE if pale else _ALIKE)
            or max(_light(color), _light(ground)) < _DARK)


def line_sides(line: IRPath) -> Iterator[tuple[tuple[float, float], tuple[float, float]]]:
    """The places on both sides of a line, every few points along it. A line along the edge of a
    shape has only one side on it, so it shows."""
    off = line.stroke.width / 2.0 + _EDGE_PT
    for (_, a, b), (verb, x, y) in pairwise(zip(line.verbs, line.points[::2], line.points[1::2], strict=True)):
        if verb == "L" and (length := math.dist((a, b), (x, y))):
            n = math.ceil(length / 2.0)
            across, down = off * (y - b) / length, off * (a - x) / length
            for k in range(n):
                at = (k + 0.5) / n
                mx, my = a + (x - a) * at, b + (y - b) * at
                yield (mx + across, my + down), (mx - across, my - down)


@dataclass(frozen=True)
class Plot:
    """What every mark is drawn with: the figure's colors and theme, the plot area, its two
    scales, the fonts, and what is drawn so far: the point symbols and the marks of each layer."""

    ir1: ResolvedFigure
    panel: Rect
    x: Position
    y: Position
    faces: FaceSet
    symbols: dict[str, Symbol] = field(default_factory=dict)
    drawn: list[list[Drawn]] = field(default_factory=lambda: [[]])
    backward: bool = False  # whether x runs from right to left
    behind: Backdrop = field(default_factory=Backdrop)

    def add_symbol(self, symbol: Symbol) -> str:
        """Keep a point symbol and return its ID. Layers share an ID only when both geometry
        and paint agree."""
        sid = symbol.id
        version = 1
        while sid in self.symbols and self.symbols[sid].path != symbol.path:
            version += 1
            sid = f"v{version}-{symbol.id}"
        self.symbols[sid] = Symbol(sid, symbol.path)
        return sid

    def edge(self, color: RGB) -> RGB:
        """The color of an edge that shows around a mark on its own color."""
        return self.ir1.theme.ink if _light(color) > _LIGHT else guides.WHITE


def _series_group(plot: Plot, items: Iterable[tuple[str, str, IRPath | Markers]]) -> Group:
    """The marks of a layer. Each item is a key, the group the mark is of, and the mark."""
    drawn = [Drawn(*item) for item in items]
    plot.drawn[-1] += drawn
    return Group(role="mark", id="series", items=_edged(plot, drawn))


def _edged(plot: Plot, drawn: Sequence[Drawn]) -> tuple[tuple[Pos, Group], ...]:
    """A group for each mark. If some of a layer's lines of one color would not show on what is
    behind them, all of that color get a wider line of another color behind them. A see-through
    line is meant to blend with what is behind it."""
    origin = Pos(0.0, 0.0)
    lines = defaultdict(list)
    for *_, mark in drawn:
        if isinstance(mark, IRPath) and mark.fill is None and mark.stroke and mark.stroke.opacity in (None, 1.0):
            lines[mark.stroke].append(mark)
    edged = {stroke for stroke, marks in lines.items() if plot.behind.blends(stroke.color, chain.from_iterable(map(line_sides, marks)))}
    out = []
    for key, _, mark in drawn:
        items = ((origin, mark),)
        if isinstance(mark, IRPath) and mark.stroke in edged:
            wide = replace(mark, stroke=Stroke(plot.edge(mark.stroke.color), mark.stroke.width + 2 * _EDGE_PT))
            items = ((origin, Group(role="edge", id="edge", items=((origin, wide),))), *items)
        out.append((origin, Group(role="mark", id=key, items=items)))
    return tuple(out)


def shows(mark: IRPath | Markers) -> bool:
    """Whether a mark leaves ink on the page: not a line of one point, or a band with no height."""
    if isinstance(mark, Markers):
        return bool(mark.positions) and mark.opacity != 0
    xs, ys = mark.points[::2], mark.points[1::2]
    if mark.stroke and mark.stroke.width and mark.stroke.opacity != 0:
        return max(max(xs) - min(xs), max(ys) - min(ys)) > SEEN_PT
    return mark.fill is not None and mark.fill_opacity != 0 and _has_area(xs, ys)


def _has_area(xs: Sequence[float], ys: Sequence[float]) -> bool:
    """Whether an outline encloses anything. One that runs back over itself does not."""
    edges = [(*sorted((start, end)),) for start, end in pairwise(zip((*xs, xs[0]), (*ys, ys[0])))]
    for left, right in pairwise(sorted(set(xs))):
        for at in (left + (right - left) / 3.0, right - (right - left) / 3.0):
            cuts = sorted(y0 + (y1 - y0) * (at - x0) / (x1 - x0) for (x0, y0), (x1, y1) in edges if x0 < at < x1)
            if any(high - low > SEEN_PT for low, high in zip(cuts[::2], cuts[1::2])):
                return True
    return False


def _group_indices(table: Table, field: str | None) -> dict[str, list[int]]:
    if field is None:
        return {"series": list(range(table.n))} if table.n else {}
    groups: dict[str, list[int]] = {}
    for i, value in enumerate(table.column(field).values):
        groups.setdefault(str(value), []).append(i)
    return groups


def _colored_rows(
    layer: ResolvedLayer, table: Table, ir1: ResolvedFigure, constant: str,
) -> Iterator[tuple[int, str, str, RGB]]:
    """Each drawn row's index, key, group and color, in key order."""
    _, cmap, _ = _layer_series_context(layer, table, ir1, constant)
    groups = table.column(layer.color_field).values if layer.color_field else ("series",) * table.n
    for i in sorted(drawn_rows(layer, table, ir1.color), key=lambda i: str(table.keys[i])):
        yield i, str(table.keys[i]), str(groups[i]), cmap[str(groups[i])]


def line_colors(layer: ResolvedLayer, table: Table) -> dict[str, str]:
    """The color group of each line that a detail column names."""
    if not layer.detail_field:
        return {}
    colors = table.column(layer.color_field).values if layer.color_field else ("series",) * table.n
    found: dict[str, str] = {}
    for name, color in zip(map(str, table.column(layer.detail_field).values), map(str, colors)):
        if color and found.setdefault(name, color) != color:  # a row with a blank group is not drawn
            first, second = sorted((found[name], color))
            raise ValueError(f"the {layer.detail_field} {name!r} is in both {first!r} and {second!r}, but a line has one color; "
                             f"give each line a name of its own, such as {f'{first} {name}'!r}")
    return found


def _line_groups(
    layer: ResolvedLayer, table: Table, levels: tuple[str, ...],
) -> Iterator[tuple[str, str, list[int]]]:
    """Each line's name, color group and rows."""
    if layer.detail_field is None:
        groups = _group_indices(table, layer.color_field)
        for level in levels:
            if level in groups:
                named = layer.color_field is None and layer.mark_key is not None
                yield layer.mark_key if named else level, level, groups[level]
        return

    groups = _group_indices(table, layer.detail_field)
    if "" in groups:
        raise ValueError("Line detail values must be non-empty")
    colors = line_colors(layer, table)
    drawn = set(drawn_rows(layer, table, dict.fromkeys(levels)))
    for detail, indices in sorted(groups.items()):
        if colors.get(detail) in levels:
            yield detail, colors[detail], [i for i in indices if i in drawn]


def _places(layer: ResolvedLayer, table: Table, plot: Plot) -> Callable[[int], tuple[float, float]]:
    """Where each row goes on the page, with its distance from its place."""
    xs, ys = table.column(layer.x_field).values, table.column(layer.y_field).values
    if layer.shift_x or layer.shift_y:
        return lambda i: (plot.x(xs[i]) + (layer.shift_x[i] if layer.shift_x else 0.0),
                          plot.y(ys[i]) + (layer.shift_y[i] if layer.shift_y else 0.0))
    return lambda i: (plot.x(xs[i]), plot.y(ys[i]))


def _line_points(
    layer: ResolvedLayer, table: Table, plot: Plot, indices: list[int],
) -> tuple[float, ...]:
    """The vertices in order of the order field if there is one, then along the line's axis."""
    place = _places(layer, table, plot)
    along, values = (1, layer.x_field) if layer.orient == "h" else (0, layer.y_field)
    order = table.column(layer.order_field).values if layer.order_field else (0,) * table.n
    ties = table.column(values).values
    ordered = sorted(indices, key=lambda i: (order[i], place(i)[along], ties[i]))
    points = list(map(place, ordered))
    return tuple(chain.from_iterable(
        stepped(points, backward=layer.order_field is None and plot.backward) if layer.step else points))


def _cartesian_line(layer: ResolvedLayer, table: Table, plot: Plot) -> Group:
    """One path per group, in the declared order of the groups."""
    levels, colors, _ = _layer_series_context(layer, table, plot.ir1, layer.color)
    widths = dict(layer.series_width)
    items = []
    for key, level, indices in _line_groups(layer, table, levels):
        points = _line_points(layer, table, plot, indices)
        path = IRPath(
            verbs=("M",) + ("L",) * (len(points) // 2 - 1),
            points=points,
            stroke=Stroke(
                color=colors[level], width=widths.get(level, layer.width),
                dash=layer.dash, opacity=layer.opacity,
            ),
        )
        items.append((key, level, path))
    return _series_group(plot, items)


def _point_style_key(layer: ResolvedLayer) -> str:
    # Preserve existing IDs. The document checks the full path for conflicts.
    if not (layer.shape or layer.stroke_color or layer.stroke_width or layer.hollow):
        return ""
    canon = f"{layer.shape}|{layer.stroke_color}|{layer.stroke_width or 0.0!r}|{int(layer.hollow)}"
    return "-" + hashlib.sha1(canon.encode()).hexdigest()[:8]


def outline_width(layer: ResolvedLayer, theme: ResolvedTheme, radius: float | None = None) -> float:
    """The width of the outline of the layer's points, or of those with this ``radius``. A hollow
    point always has one, or it would not show."""
    if layer.stroke_width or (layer.stroke_width == 0 and not layer.hollow):
        return layer.stroke_width
    if layer.hollow or layer.stroke_color:
        return max(_OUTLINE_PT, theme.dot_stroke_width_pt)
    return theme.dot_stroke_width_pt if (layer.r if radius is None else radius) >= _MIN_OUTLINED_R else 0.0


def bar_outline(layer: ResolvedLayer, theme: ResolvedTheme) -> float:
    """The width of a bar's outline. A bar without a fill always has one, or it would not show.
    A thin bar has a thinner one, so that it does not cover the bar beside it."""
    width = theme.bar_stroke_width_pt or (_OUTLINE_PT if layer.fill_opacity == 0 else 0.0)
    return min(width, layer.bar_size / 3.0) if layer.bar_size else width


def _outline(layer: ResolvedLayer, theme: ResolvedTheme, fill: RGB, width: float) -> Stroke | None:
    """A bar's outline. Without a fill, it takes the color of the bar's group."""
    color = fill if layer.fill_opacity == 0 and layer.color_field else theme.bar_stroke_color
    return Stroke(color=color, width=width, opacity=layer.stroke_opacity) if width else None


def dot_reach(layer: ResolvedLayer, theme: ResolvedTheme) -> float:
    """How far the ink of the layer's largest round point reaches from its center."""
    radius = max([layer.r, *(r for _, r in layer.series_r)])
    return radius + outline_width(layer, theme, radius) / 2.0


def _point_stroke(layer: ResolvedLayer, theme: ResolvedTheme, own: RGB, radius: float) -> Stroke | None:
    """A point's outline, in the layer's stroke color, else a hollow point's own color, else
    the theme's."""
    width = outline_width(layer, theme, radius)
    if width <= 0.0:
        return None
    color = hex_rgb(layer.stroke_color) if layer.stroke_color else own if layer.hollow or theme.open_dots else theme.dot_stroke_color
    return Stroke(color=color, width=width)


def point_ink(
    layer: ResolvedLayer, theme: ResolvedTheme, color: RGB, radius: float,
) -> tuple[RGB | None, Stroke | None]:
    """The fill and outline of the points of a group with this ``color``."""
    stroke = _point_stroke(layer, theme, color, radius)
    white = theme.open_dots and not layer.solid and stroke and not layer.stroke_color
    return None if layer.hollow else guides.WHITE if white else color, stroke


def _point_symbol(
    layer: ResolvedLayer, symbol_id: str, radius: float, fill: RGB | None, stroke: Stroke | None,
) -> Symbol:
    if layer.shape:
        return guides.path_symbol(symbol_id, layer.shape, radius, fill, stroke)
    return guides.dot_symbol(symbol_id, radius, fill, stroke)


def _cartesian_point(layer: ResolvedLayer, table: Table, plot: Plot) -> Group:
    """One symbol and one batch of points per group, sorted by row key."""
    place = _places(layer, table, plot)
    groups = _group_indices(table, layer.color_field)
    levels, colors, own = _layer_series_context(layer, table, plot.ir1, layer.fill)
    radii, style_key = dict(layer.series_r), _point_style_key(layer)
    items = []
    for i, level in enumerate(levels):
        color, radius = colors[level], radii.get(level, layer.r)
        fill, stroke = point_ink(layer, plot.ir1.theme, color, radius)
        rows = [(str(table.keys[row]), place(row)) for row in groups.get(level, ())]
        if fill:
            stroke = _edge_stroke(plot, fill, stroke, [at for _, at in rows])
        sid = plot.add_symbol(_point_symbol(
            layer, f"cart-pt-{f'od-{level}' if own else i}{style_key}", radius, fill, stroke))
        if level in groups:
            items.append((level, level, _markers(sid, rows, layer.opacity)))
    return _series_group(plot, items)


def _edge_stroke(plot: Plot, fill: RGB, stroke: Stroke | None, places: Sequence[tuple[float, float]]) -> Stroke | None:
    """The outline of dots or bars, or one that shows if neither it nor the fill does."""
    inks = [fill, stroke.color] if stroke else [fill]
    if all(plot.behind.blends(ink, ((at,) for at in places)) for ink in inks):
        return Stroke(plot.edge(fill), _EDGE_PT)
    return stroke


def _markers(
    symbol_id: str, rows: list[tuple[str, tuple[float, float]]], opacity: float | None,
) -> Markers:
    rows.sort(key=lambda row: row[0])
    return Markers(
        symbol_id=symbol_id,
        positions=tuple(point for _, point in rows),
        keys=tuple(key for key, _ in rows),
        opacity=opacity,
    )


def _quantize_hex(c: RGB) -> str:
    """The color as 8-bit hex. Points with the same one share a symbol."""
    def ch(v: float) -> int:
        return max(0, min(255, round(v * 255)))
    return f"{ch(c.r):02x}{ch(c.g):02x}{ch(c.b):02x}"


def _cartesian_color_point(
    layer: ResolvedLayer, table: Table, plot: Plot, color_scale: SequentialColorScale,
) -> Group:
    """Points colored by a number: one symbol and one batch per distinct color. A hollow point
    shows its color in the outline."""
    if layer.hollow and layer.stroke_color:
        raise ValueError(
            "hollow points show a continuous color in their outline; remove stroke_color"
        )
    place = _places(layer, table, plot)
    c_col = table.column(layer.color_field).values
    buckets: dict[str, list[tuple[str, tuple[float, float]]]] = {}
    for i in range(table.n):
        hx = _quantize_hex(color_scale(float(c_col[i])))
        buckets.setdefault(hx, []).append((str(table.keys[i]), place(i)))
    style_key = _point_style_key(layer)
    items = []
    for hx, rows in sorted(buckets.items()):
        color = hex_rgb("#" + hx)
        stroke = _point_stroke(layer, plot.ir1.theme, color, layer.r)
        sid = plot.add_symbol(_point_symbol(
            layer, f"cs-{hx}{style_key}", layer.r, None if layer.hollow else color,
            stroke if layer.hollow else _edge_stroke(plot, color, stroke, [at for _, at in rows])))
        items.append((hx, hx, _markers(sid, rows, layer.opacity)))
    return _series_group(plot, items)


def _polygon(
    vertices: Iterable[tuple[float, float]], fill: RGB, *,
    fill_opacity: float | None, stroke: Stroke | None = None,
) -> IRPath:
    points = tuple(chain.from_iterable(vertices))
    return IRPath(
        verbs=("M",) + ("L",) * (len(points) // 2 - 1) + ("Z",),
        points=points,
        fill=fill,
        stroke=stroke,
        fill_opacity=fill_opacity,
    )


def _cartesian_area(layer: ResolvedLayer, table: Table, plot: Plot) -> Group:
    """One filled shape per group: the top edge forward, then the lower edge or baseline back.
    Rows with a blank group are left out."""
    name, own = layer.mark_key or "area", hex_rgb(layer.fill or _AREA_FILL)
    names = table.column(layer.color_field).values if layer.color_field else ("",) * table.n
    groups: dict[str, list[int]] = {}
    for i in drawn_rows(layer, table, plot.ir1.color):
        groups.setdefault(str(names[i]), []).append(i)
    return _series_group(plot, [
        (f"{name}/{group}" if len(groups) > 1 else name, group,
         _area(layer, table, plot, members, own if layer.fill else plot.ir1.color.get(group, own)))
        for group, members in sorted(groups.items())
    ])


def _area(layer: ResolvedLayer, table: Table, plot: Plot, idxs: list[int], fill: RGB) -> IRPath:
    x, y = table.column(layer.x_field).values, table.column(layer.y_field).values
    place = _places(layer, table, plot)
    if layer.x2_field is not None:
        x2 = table.column(layer.x2_field).values
        rows = sorted((place(i)[1], plot.x(x[i]), plot.x(x2[i])) for i in idxs)
        near, far = [(start, at) for at, start, _ in rows], [(end, at) for at, _, end in rows]
    else:
        low, high = (y, table.column(layer.y2_field).values) if layer.y2_field else ((layer.baseline,) * table.n, y)
        rows = sorted((place(i)[0], plot.y(low[i]), plot.y(high[i])) for i in idxs)
        near, far = [(at, start) for at, start, _ in rows], [(at, end) for at, _, end in rows]
    if layer.step:
        near, far = stepped(near, backward=plot.backward), stepped(far, backward=plot.backward)
    return _polygon(
        chain(far, reversed(near)), fill,
        fill_opacity=plot.ir1.theme.area_fill_opacity if layer.fill_opacity is None else layer.fill_opacity,
    )


def _cartesian_rule(layer: ResolvedLayer, table: Table, plot: Plot) -> Group:
    """One line across the panel at a constant x or y."""
    key = layer.mark_key or "rule"
    if layer.x_const is not None:                      # vertical
        x = plot.x(layer.x_const)
        points = (x, plot.panel.y, x, plot.panel.y + plot.panel.h)
    else:                                              # horizontal
        y = plot.y(layer.y_const)
        points = (plot.panel.x, y, plot.panel.x + plot.panel.w, y)
    rule_color = hex_rgb(layer.color) if layer.color else plot.ir1.theme.ink
    path = IRPath(
        verbs=("M", "L"),
        points=points,
        stroke=Stroke(color=rule_color, width=layer.width, dash=layer.dash,
                      opacity=layer.opacity),
    )
    return _edged(plot, [Drawn(key, key, path)])[0][1]


def _cartesian_segment(layer: ResolvedLayer, table: Table, plot: Plot) -> Group:
    """One straight line per row, from x to x2 or from y to y2, with an optional cap at each end."""
    place, half = _places(layer, table, plot), layer.cap / 2.0
    y2_col = table.column(layer.y2_field).values if layer.y2_field else None
    x2_col = table.column(layer.x2_field).values if layer.x2_field else None
    items = []
    for i, key, name, ink in _colored_rows(layer, table, plot.ir1, layer.color):
        x, y = place(i)
        if x2_col is not None:
            end = plot.x(x2_col[i])
            points = (x, y, end, y)
            caps = (x, y - half, x, y + half, end, y - half, end, y + half)
        else:
            end = plot.y(y2_col[i])
            points = (x, y, x, end)
            caps = (x - half, y, x + half, y, x - half, end, x + half, end)
        if half:
            points += caps
        path = IRPath(
            verbs=("M", "L") * (len(points) // 4),
            points=points,
            stroke=Stroke(color=ink, width=layer.width, dash=layer.dash,
                          opacity=layer.opacity),
        )
        items.append((f"segment/{key}", name, path))
    return _series_group(plot, items)


_BEZIER_K = 0.5522847498307936


def _rect_path(x0: float, y0: float, x1: float, y1: float, r: float,
               fill: RGB | None, stroke: Stroke | None, fill_opacity: float | None = None,
               *, round_end: str = "") -> IRPath:
    rr = min(r, abs(x1 - x0) / 2, abs(y1 - y0) / 2)
    if rr <= 0.0:
        return IRPath(
            verbs=("M", "L", "L", "L", "Z"),
            points=(x0, y0, x1, y0, x1, y1, x0, y1),
            fill=fill, stroke=stroke, fill_opacity=fill_opacity,
        )
    xmin, xmax = min(x0, x1), max(x0, x1)
    ymin, ymax = min(y0, y1), max(y0, y1)
    k = rr * (1.0 - _BEZIER_K)
    if round_end:
        horizontal = round_end == "x2"
        lo, hi, base, tip = (ymin, ymax, x0, x1) if horizontal else (xmin, xmax, y0, y1)
        dr, dk = math.copysign(rr, tip - base), math.copysign(k, tip - base)
        # Pair each tip vertex/control point with a point on a straight edge
        # near the base so the mean of the path points stays at the bar center.
        side = (lo + rr, lo, lo, lo, lo, lo, lo + k, lo + rr)
        length = (base, base, base + dk, base + dr, tip - dr, tip - dk, tip, tip)
        across = (*side, *(lo + (hi - v) for v in reversed(side)))
        along = (*length, *reversed(length))
        pairs = zip(along, across) if horizontal else zip(across, along)
        return IRPath(
            verbs=tuple("MLLLLCLCLLLLZ"), points=tuple(chain.from_iterable(pairs)),
            fill=fill, stroke=stroke, fill_opacity=fill_opacity,
        )
    # The closed path repeats its start point. The zero-length line after the bottom-right
    # corner repeats the opposite point, so the mean of the points stays at the centre.
    return IRPath(
        verbs=("M", "L", "C", "L", "C", "L", "L", "C", "L", "C", "Z"),
        points=(
            xmin + rr, ymin,
            xmax - rr, ymin,
            xmax - k, ymin, xmax, ymin + k, xmax, ymin + rr,
            xmax, ymax - rr,
            xmax, ymax - k, xmax - k, ymax, xmax - rr, ymax,
            xmax - rr, ymax,
            xmin + rr, ymax,
            xmin + k, ymax, xmin, ymax - k, xmin, ymax - rr,
            xmin, ymin + rr,
            xmin, ymin + k, xmin + k, ymin, xmin + rr, ymin,
        ),
        fill=fill, stroke=stroke, fill_opacity=fill_opacity,
    )


def _cartesian_bar(layer: ResolvedLayer, table: Table, plot: Plot) -> Group:
    """One bar per row, centred on its category, from the baseline to its value."""
    place = _places(layer, table, plot)
    horizontal = layer.orient == "h"
    starts = table.column(layer.start_field).values if layer.start_field else (layer.baseline,) * table.n
    half = layer.bar_size / 2.0
    outline = bar_outline(layer, plot.ir1.theme)
    rows = list(_colored_rows(layer, table, plot.ir1, layer.fill))
    ends = defaultdict(list)  # by color, a place just past the end of each bar
    for i, _, _, fill in rows if layer.fill_opacity in (None, 1.0) else ():
        x, y = place(i)
        if horizontal:
            x += math.copysign(_EDGE_PT, x - plot.x(starts[i]))
        else:
            y += math.copysign(_EDGE_PT, y - plot.y(starts[i]))
        ends[fill].append((x, y))
    items = []
    for i, key, name, fill in rows:
        stroke = _outline(layer, plot.ir1.theme, fill, outline)
        if fill in ends:
            stroke = _edge_stroke(plot, fill, stroke, ends[fill])
        x, y = place(i)
        if horizontal:
            x0, x1 = plot.x(starts[i]), x
            y0, y1 = y - half, y + half
        else:
            y0, y1 = plot.y(starts[i]), y
            x0, x1 = x - half, x + half
        rounded = plot.ir1.theme.round_bars and (not layer.stack or i in layer.outer)
        radius = layer.corner_radius if rounded else 0.0
        rect = _rect_path(
            x0, y0, x1, y1, radius, fill, stroke,
            fill_opacity=layer.fill_opacity, round_end="x2" if horizontal else "y2",
        )
        items.append((key, name, rect))
    return _series_group(plot, items)


def _cartesian_rect_xy(layer: ResolvedLayer, table: Table, plot: Plot) -> Group:
    """One rectangle per row, from (x, y) to (x2, y2)."""
    x_col = table.column(layer.x_field).values
    x2_col = table.column(layer.x2_field).values
    y_col = table.column(layer.y_field).values
    y2_col = table.column(layer.y2_field).values
    items = []
    for i, key, name, fill in _colored_rows(layer, table, plot.ir1, layer.fill):
        stroke = _outline(layer, plot.ir1.theme, fill, layer.width)
        x0, x1 = plot.x(x_col[i]), plot.x(x2_col[i])
        y0, y1 = plot.y(y_col[i]), plot.y(y2_col[i])
        rect = _rect_path(
            x0, y0, x1, y1,
            layer.corner_radius, fill, stroke, fill_opacity=layer.fill_opacity,
            round_end=layer.round_end,
        )
        items.append((key, name, rect))
    return _series_group(plot, items)


def _cartesian_text(layer: ResolvedLayer, table: Table, plot: Plot) -> Group:
    inter = plot.faces.at(layer.text_weight)
    fill = hex_rgb(layer.fill) if layer.fill else plot.ir1.theme.ink
    size = layer.text_size or plot.ir1.theme.label_size_pt
    if layer.text_field is not None:
        labels = table.column(layer.text_field, printed=True).values
        ys = table.column(layer.y_field).values
        xs = table.column(layer.x_field).values if layer.x_field else None
        baseline = guides._half_x_height(size)
        items = []
        for i, key, name, ink in _colored_rows(layer, table, plot.ir1, layer.fill):
            value = xs[i] if xs is not None else layer.x_const
            x = plot.panel.x + plot.panel.w if value is None else plot.x(value)
            pos, run = guides.place_text(
                inter, format(labels[i], layer.text_format), size, fill if layer.fill else ink,
                x=x + layer.dx, y=plot.y(ys[i]) + layer.dy, baseline_dy=baseline,
                align=layer.align, role="annotation", weight=layer.text_weight,
            )
            items.append((pos, Group("annotation", key, ((Pos(0., 0.), run),))))
        return Group("annotation", "row-labels", tuple(items))

    px = plot.x(layer.x_const) + layer.dx
    py = plot.y(layer.y_const) + layer.dy
    transform = Transform()
    if layer.text_angle:
        # Rotate a local run about the data anchor. SVG angles have the
        # opposite sign from guides.rotate_about.
        transform = guides.rotate_about(-layer.text_angle, (px, py))
        px, py = 0.0, 0.0
    item = guides.place_text(
        inter, layer.text_content, size, fill,
        x=px, y=py, align=layer.align, role="annotation",
        weight=layer.text_weight,
    )
    return Group(role="annotation", id="annotation", items=(item,), transform=transform)


def _cartesian_sig_bracket(layer: ResolvedLayer, table: Table, plot: Plot) -> Group:
    """A line between two positions, a hook at each end, and an optional label at the middle."""
    ink = hex_rgb(layer.color) if layer.color else plot.ir1.theme.ink
    stroke = Stroke(color=ink, width=layer.width)
    base = layer.mark_key or "bracket"

    def _seg(key: str, pts: tuple) -> tuple[Pos, Group]:
        path = IRPath(verbs=("M", "L"), points=pts, stroke=stroke)
        return (Pos(0.0, 0.0),
                Group(role="mark", id=key, items=((Pos(0.0, 0.0), path),)))

    if layer.y2_const is not None:                      # vertical span
        x = plot.x(layer.x_const) + layer.offset_pt
        xh = (x - layer.hook if layer.hook_unit == "pt" else
              plot.x(layer.x_const - layer.hook) + layer.offset_pt)  # type: ignore[operator]
        ya, yb = plot.y(layer.y_const), plot.y(layer.y2_const)
        y_top, y_bot = min(ya, yb), max(ya, yb)
        items = [
            _seg(f"segment/{base}", (x, ya, x, yb)),
            _seg(f"segment/{base}/top", (xh, y_top, x, y_top)),
            _seg(f"segment/{base}/bottom", (xh, y_bot, x, y_bot)),
        ]
        mid = (x, (ya + yb) / 2.0)
        align = "left"
    else:                                               # horizontal span
        y = plot.y(layer.y_const) - layer.offset_pt
        yh = (y + layer.hook if layer.hook_unit == "pt" else
              plot.y(layer.y_const - layer.hook) - layer.offset_pt)  # type: ignore[operator]
        xa, xb = plot.x(layer.x_const), plot.x(layer.x2_const)
        x_left, x_right = min(xa, xb), max(xa, xb)
        items = [
            _seg(f"segment/{base}", (xa, y, xb, y)),
            _seg(f"segment/{base}/left", (x_left, y, x_left, yh)),
            _seg(f"segment/{base}/right", (x_right, y, x_right, yh)),
        ]
        mid = ((xa + xb) / 2.0, y)
        align = "center"
    if layer.text_content:
        inter = plot.faces.at(layer.text_weight)
        size = layer.text_size if layer.text_size else plot.ir1.theme.label_size_pt
        tfill = hex_rgb(layer.fill) if layer.fill else ink
        pos, gr = guides.place_text(
            inter, layer.text_content, size, tfill,
            x=mid[0] + layer.dx, y=mid[1] + layer.dy, align=align,
            role="annotation", weight=layer.text_weight,
        )
        items.append((
            Pos(0.0, 0.0),
            Group(role="annotation", id=f"{base}-label", items=((pos, gr),)),
        ))
    return Group(role="mark", id=f"series-{base}", items=tuple(items))


# Points along an arc: evenly spaced, at most this far apart. The small allowance in
# ``_arc_vertices`` keeps the count stable when a span is read back from a rounded SVG.
ARC_PITCH = math.pi / 90.0  # 2 degrees


def _arc_vertices(cx: float, cy: float, radius: float,
                  theta: float, theta2: float) -> list[tuple[float, float]]:
    """The centre, then points along the arc. Angle 0 is at 12 o'clock, clockwise."""
    span = theta2 - theta
    if span < 0.0:
        raise ValueError(f"arc span must be >= 0, got theta={theta}, "
                         f"theta2={theta2} (span {span})")
    if span > math.tau * (1 + 1e-6):
        raise ValueError(f"an arc from {theta:g} to {theta2:g} is more than a full turn; angles are in radians, "
                         "and a full turn is 2 * math.pi")
    k = max(3, math.ceil(span / ARC_PITCH - 1e-3) + 1)
    verts = [(cx, cy)]
    for i in range(k):
        angle = theta + span * i / (k - 1)
        verts.append((cx + radius * math.sin(angle), cy - radius * math.cos(angle)))
    return verts


def _cartesian_arc(layer: ResolvedLayer, table: Table, plot: Plot) -> Group:
    """One filled sector per row, centred on (x, y)."""
    x_col = table.column(layer.x_field).values
    y_col = table.column(layer.y_field).values
    t_col = table.column(layer.theta_field).values
    t2_col = table.column(layer.theta2_field).values
    stroke = (Stroke(color=hex_rgb(layer.stroke_color),
                     width=layer.stroke_width)
              if layer.stroke_color and layer.stroke_width else None)
    items = []
    for i, key, name, fill in _colored_rows(layer, table, plot.ir1, ""):
        verts = _arc_vertices(
            plot.x(x_col[i]), plot.y(y_col[i]), layer.r,
            float(t_col[i]), float(t2_col[i]))
        path = _polygon(verts, fill, stroke=stroke, fill_opacity=layer.fill_opacity)
        items.append((f"arc/{key}", name, path))
    return _series_group(plot, items)


CARTESIAN_MARKS: dict[str, Callable] = {
    "line": _cartesian_line,
    "point": _cartesian_point,
    "area": _cartesian_area,
    "rule": _cartesian_rule,
    "text": _cartesian_text,
    "bar": _cartesian_bar,
    "segment": _cartesian_segment,
    "rect_xy": _cartesian_rect_xy,
    "sig_bracket": _cartesian_sig_bracket,
    "arc": _cartesian_arc,
}
