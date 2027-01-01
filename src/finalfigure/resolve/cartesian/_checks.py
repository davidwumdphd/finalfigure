"""Checks that hold for every mark: style values, data positions, and text."""

import math
import re
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Sequence
from itertools import batched, chain, combinations, pairwise, zip_longest
from typing import NamedTuple

from finalfigure import guides
from finalfigure.fonts import FaceSet
from finalfigure.geom import GlyphRun, Group, Markers, Path, Rect, Symbol, _apply, _placed_items
from finalfigure.ink import InkBox, corners, glyph_run_ink, path_ink, polygons_have_gap, text_boxes
from finalfigure.resolve.pipeline import ResolvedLayer
from finalfigure.spec.data import Table

from ._infer import _ISO_DATE, _constants, layer_columns
from ._layers import EDGE_PT, bar_sides, drawn_rows, paths
from ._marks import SEEN_PT, Backdrop, Drawn, Shape, line_colors, line_sides, shows, solid

_HEX = re.compile(r"#[0-9a-fA-F]{6}")
_CATEGORY_GAP_PT = 2.0
_FREE_SHARE = 0.25  # of a bar's end must be in sight


def check_style(layer: ResolvedLayer) -> None:
    """Reject style values that no renderer can draw."""
    kind = layer.mark_kind
    sizes = {
        "radius": layer.r, "width": layer.width, "stroke width": layer.stroke_width or 0.0,
        "corner radius": layer.corner_radius, "size": layer.bar_size, "text size": layer.text_size,
        **{f"width for {name!r}": value for name, value in layer.series_width},
        **{f"radius for {name!r}": value for name, value in layer.series_r},
        **{f"dash entry {i + 1}": value for i, value in enumerate(layer.dash)},
    }
    for name, value in sizes.items():
        if value < 0.0:
            raise ValueError(f"{kind} {name} must not be negative, got {value!r}")
    if layer.align not in ("left", "center", "right"):
        raise ValueError(f"{kind} align must be left, center or right, got {layer.align!r}")
    if layer.dash and not any(layer.dash):
        raise ValueError(f"{kind} dash needs at least one length above zero")
    for name, value in (("opacity", layer.opacity), ("fill opacity", layer.fill_opacity),
                        ("stroke opacity", layer.stroke_opacity)):
        if value is not None and not 0.0 <= value <= 1.0:
            raise ValueError(f"{kind} {name} must be between 0 and 1, got {value!r}")
    if layer.shape:
        box = path_ink(guides.path_symbol("", layer.shape, 1.0, None, None).path)
        if not all(map(math.isfinite, (box.x0, box.y0, box.x1, box.y1))) or box.x0 == box.x1 or box.y0 == box.y1:
            raise ValueError(f"point shape {layer.shape!r} has no drawable area")
    for name, value in (("color", layer.color), ("fill", layer.fill), ("stroke color", layer.stroke_color)):
        if value and not _HEX.fullmatch(value):
            raise ValueError(f"{kind} {name} must be #rrggbb, got {value!r}")


def can_crop(layer: ResolvedLayer) -> tuple[bool, bool]:
    """Whether a set range on x and on y may cut a layer off. A bar, or an area that rises from
    a baseline, shows an amount, which must be whole. So must the height of a band."""
    if layer.mark_kind in ("bar", "text") or layer.binned and layer.mark_kind == "rect_xy":
        return False, False
    if layer.mark_kind == "area":
        return not layer.x2_field, bool(layer.x2_field)
    return True, True


def check_positions(
    layer: ResolvedLayer, table: Table, color: dict, panel: Rect,
    x_scale: Callable[[object], float], y_scale: Callable[[object], float],
    *, crop: tuple[bool, bool] = (False, False),
) -> None:
    """Reject data the drawing would misplace, hide, or draw in an unstable order.

    ``crop`` allows values outside the plot on x and on y, where the layer ``can_crop``."""
    kind = layer.mark_kind
    if kind == "text" and (not layer.text_field or layer.x_field is not None or layer.x_const is not None):
        return
    crop = tuple(map(min, crop, can_crop(layer)))
    rows = drawn_rows(layer, table, color)
    for channel, scale, lo, size, cropped in (
        ("x", x_scale, panel.x, panel.w, crop[0]), ("y", y_scale, panel.y, panel.h, crop[1]),
    ):
        found = [(c.values[i], c.name) for c in layer_columns(layer, table, channel) for i in rows]
        found += [(value, "constant") for value in _constants(layer, channel)]
        filled = kind == "bar" or (kind == "area" and layer.x2_field is None and layer.y2_field is None)
        if filled and channel == ("x" if layer.orient == "h" else "y"):
            found.append((layer.baseline, "baseline"))
        for value, name in found:
            position = scale(value)
            if not math.isfinite(position):
                raise ValueError(f"{kind} {channel} value {value!r} ({name}) is not a finite number")
            if not cropped and not lo - EDGE_PT <= position <= lo + size + EDGE_PT:
                raise ValueError(f"{kind} {channel} value {value!r} ({name}) is outside the declared {channel} range")

    if kind not in ("bar", "line", "area"):
        return
    channel, scale = ("y", y_scale) if _along_y(layer) else ("x", x_scale)
    column = layer_columns(layer, table, channel)[0]
    places = {i: round(scale(column.values[i]), 6) for i in rows}
    split = layer.dodge_field or (layer.color_field if layer.stack else None)
    groups = tuple(map(str, table.column(split).values)) if split else ("",) * table.n
    names, order = paths(layer, table), ("",) * table.n
    if kind == "bar" and not split:  # two bars fit on a category when they point away from each other
        sides = bar_sides(layer, table, rows)
        names = tuple(str(sides.get(i)) for i in range(table.n))
    elif kind != "bar":
        if kind == "line":
            line_colors(layer, table)
        _check_joined(layer, names, groups, places)
        if layer.order_field:
            order = table.column(layer.order_field).values
    seen: dict[tuple[str, str, object, float], object] = {}
    for i, place in places.items():
        spot = names[i], groups[i], order[i], place
        if spot in seen:
            fix = {"bar": "draw one bar per category, or summarize repeats with ff.summary()",
                   "line": "draw the means with ff.summary(), split the line with color= or detail=, or map order= to a "
                           "column that sets the path",
                   "area": "use one row per position"}[kind]
            if layer.order_field:
                fix = f"map color= or detail= to split the line, or give each row its own {layer.order_field!r}"
            raise ValueError(f"{kind} rows share one {channel} position ({seen[spot]!r} and {column.values[i]!r}); {fix}")
        seen[spot] = column.values[i]


def _check_joined(layer: ResolvedLayer, names: Sequence[str], groups: Sequence[str], places: dict[int, float]) -> None:
    """A path can join the groups of one category, as for paired samples. One that goes on to
    other categories needs a single group in each, or it would run back and forth."""
    found: dict[str, dict[float, set[str]]] = defaultdict(lambda: defaultdict(set))
    for i, place in places.items():
        found[names[i]][place].add(groups[i])
    if any(len(path) > 1 and max(map(len, path.values())) > 1 for path in found.values()):
        fix = ("map detail= to a column that tells them apart" if layer.detail_field
               else f"map {'detail' if layer.mark_kind == 'line' else 'color'}={layer.dodge_field!r}")
        raise ValueError(f"the {layer.mark_kind} would join several groups of {layer.dodge_field!r}; {fix}")


def _along_y(layer: ResolvedLayer) -> bool:
    return layer.x2_field is not None or layer.orient == "h"


def check_alone(layers: Sequence[ResolvedLayer], drawn: Sequence[Sequence[Drawn]]) -> None:
    """Reject a line or area of one value, which has no length and does not show, unless
    another layer shows that value, in the same group."""
    for layer, marks in zip(layers, drawn, strict=True):
        if layer.mark_kind not in ("line", "area"):
            continue
        along = 1 if _along_y(layer) else 0
        alone = [mark for mark in marks if _length(mark.mark.points[along::2]) <= SEEN_PT
                 and not (layer.mark_kind == "line" and shows(mark.mark))]
        shown = defaultdict(set)
        for own, others in zip(layers, drawn, strict=True) if alone else ():
            if own is not layer and (own.color_field or not layer.color_field):
                for other in others:
                    if shows(other.mark):
                        shown[other.group if layer.color_field else None] |= _spots(other.mark)
        for key, group, mark in alone:
            # An area starts at its value. Its base is a value only when the data has one.
            own = mark.points if layer.mark_kind == "line" or layer.x2_field or layer.y2_field else mark.points[:2]
            if not _places(own) <= shown[group if layer.color_field else None]:
                where = f" for {key if layer.detail_field else group!r}" if layer.detail_field or layer.color_field else ""
                raise ValueError(f"{layer.mark_kind} needs at least two {'xy'[along]} values{where}; draw one value with "
                                 "ff.point()" + (", in the same color" if layer.color_field else ""))


def _length(ends: Sequence[float]) -> float:
    return max(ends) - min(ends)


def _places(points: Iterable[float]) -> set[tuple[float, float]]:
    return set(batched((round(value, 6) for value in points), 2))


def _spots(mark: Path | Markers) -> set[tuple[float, float]]:
    """The places a mark shows: its points, and the middle of each side of a bar."""
    if isinstance(mark, Markers):
        return _places(chain.from_iterable(mark.positions))
    if mark.verbs[-1] != "Z":
        return _places(mark.points)
    xs, ys = mark.points[::2], mark.points[1::2]
    x, y = (min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0
    return _places((*mark.points, x, min(ys), x, max(ys), min(xs), y, max(xs), y))


class _Bar(NamedTuple):
    across: int  # 0 when the bar is upright
    low: float
    high: float
    stack: object  # the same for the parts of one stack
    name: object
    near: float
    far: float
    end: float
    solid: bool
    layer: int
    track: bool  # its layer draws one length everywhere, such as the 100% behind each value


def check_bars(
    layers: Sequence[ResolvedLayer], drawn: Sequence[Sequence[Drawn]], table: Table,
    x: Callable[[object], float], y: Callable[[object], float],
) -> None:
    """Reject a bar whose end is behind the bars drawn after it, because no one can read its
    value, and one that bars of its own length cover, unless its layer shows that length elsewhere."""
    bars: list[_Bar] = []
    for number, (layer, marks) in enumerate(zip(layers, drawn, strict=True)):
        if layer.mark_kind != "bar":
            continue
        across, base = (1, x(layer.baseline)) if layer.orient == "h" else (0, y(layer.baseline))
        rows = layer.rows(table)
        named = dict(zip(rows.keys, rows.column(layer.y_field if across else layer.x_field).values, strict=True))
        track = len({(group, *(round(at, 6) for at in bar.points[1 - across::2])) for _, group, bar in marks}) == 1
        for key, _, bar in marks:
            side, reach = bar.points[across::2], bar.points[1 - across::2]
            edge = bar.stroke.width / 2.0 if bar.stroke else 0.0
            stack = (id(layer), min(side)) if layer.stack else len(bars)
            bars.append(_Bar(across, min(side) - edge, max(side) + edge, stack, named[key], min(reach), max(reach),
                             max(reach, key=lambda end: abs(end - base)), solid(bar), number, track))
    fronts = sorted(range(len(bars)), key=lambda i: bars[i][:2])
    lows = [bars[i][:2] for i in fronts]
    widest = max((bar.high - bar.low for bar in bars), default=0.0)

    def hidden(i: int, *, equal: bool) -> bool:
        bar = bars[i]
        beside = fronts[bisect_left(lows, (bar.across, bar.low - widest)):bisect_right(lows, (bar.across, bar.high))]
        covers: dict[object, list[_Bar]] = {}
        for n in beside:
            if n > i and bars[n].solid and bars[n].stack != bar.stack:
                covers.setdefault(bars[n].stack, []).append(bars[n])
        at, free = bar.low, 0.0
        for parts in covers.values():  # the parts of a stack cover what is behind them together
            near, far = min(part.near for part in parts), max(part.far for part in parts)
            whole = near - EDGE_PT <= bar.near < bar.far - EDGE_PT and bar.far <= far + EDGE_PT
            if equal and whole or near + EDGE_PT < bar.end < far - EDGE_PT:
                free += max(0.0, parts[0].low - at)
                at = max(at, parts[0].high)
        return free + max(0.0, bar.high - at) < (bar.high - bar.low) * _FREE_SHARE

    for i, bar in enumerate(bars):
        if hidden(i, equal=False) or hidden(i, equal=True) and not (bar.track and any(
                other.layer == bar.layer and not hidden(n, equal=True) for n, other in enumerate(bars))):
            raise ValueError(f"the end of the bar at {bar.name!r} is hidden behind other bars; make the bars in front "
                             "narrower with ff.bar(size=) or see-through with fill_opacity=, or make the figure wider")


def check_hidden(layers: Sequence[ResolvedLayer], marks: Sequence[Group], drawn: Sequence[Sequence[Drawn]],
                 symbols: dict[str, Symbol], faces: FaceSet) -> None:
    """Reject a mark that lies entirely behind a solid shape drawn after it, and text that lies even
    partly behind a bar or rectangle. ``check_bars`` has its own rule for bars behind bars.
    Also reject text and rings of the color of what they are drawn on."""
    _check_contrast(layers, marks, drawn, symbols, faces)
    _check_behind_areas(layers, drawn)
    fronts: list[tuple[float, float, float, float, int, int, str]] = []
    for n, layer in enumerate(layers):
        if layer.mark_kind in ("bar", "rect_xy"):
            whole: dict[object, tuple[InkBox, int, str]] = {}  # the parts of a stack hide what is behind them together
            for i, (_, group, mark) in enumerate(drawn[n]):
                if solid(mark):
                    part = min(mark.points[1 if layer.orient == "h" else 0::2]) if layer.stack else i
                    box = path_ink(mark)
                    if part in whole:
                        box = whole[part][0].union(box)
                    whole[part] = box, i, group
            fronts += ((box.x0, box.y0, box.x1, box.y1, n, i, group) for box, i, group in whole.values())
    if not fronts:
        return
    fronts.sort()
    lefts, widest = [front[0] for front in fronts], max(front[2] - front[0] for front in fronts)
    shapes = {name: path_ink(symbol.path) for name, symbol in symbols.items()}

    def hiding(box: InkBox, text: bool = False) -> Iterator[tuple[int, int, str]]:
        for x0, y0, x1, y1, *front in fronts[bisect_left(lefts, box.x0 - widest):bisect_right(lefts, box.x1)]:
            if (x0 < box.x1 - EDGE_PT and box.x0 < x1 - EDGE_PT and y0 < box.y1 - EDGE_PT and box.y0 < y1 - EDGE_PT
                    if text else x0 <= box.x0 + EDGE_PT and box.x1 <= x1 + EDGE_PT
                    and y0 <= box.y0 + EDGE_PT and box.y1 <= y1 + EDGE_PT):
                yield front

    for n, (layer, group) in enumerate(zip(layers, marks)):  # labels come after, on top
        for box, text in _ink_boxes(group, shapes, faces) if n < max(front[4] for front in fronts) else ():
            for front, *_ in hiding(box, text):
                kind = layers[front].mark_kind
                if front > n and not layer.mark_kind == kind == "bar":
                    raise ValueError(f"a {layer.mark_kind} is hidden behind the {kind} layer that was added after it; "
                                     f"add the {kind} layer first, or make it see-through with ff.{kind}(fill_opacity=)")
        for i, (_, name, mark) in enumerate(drawn[n]) if layer.mark_kind == "rect_xy" and layer.color_field else ():
            if shows(mark) and any(front == n and j > i and other != name for front, j, other in hiding(path_ink(mark))):
                raise ValueError(f"a rectangle of {name!r} is hidden behind another group; make them see-through with "
                                 "ff.rect_xy(fill_opacity=)")


def _check_behind_areas(layers: Sequence[ResolvedLayer], drawn: Sequence[Sequence[Drawn]]) -> None:
    """Reject a mark that lies entirely behind the solid areas drawn after it. For an area, only
    those of its own layer count, because areas in layers of their own can build one shape."""
    areas = [(n, i, Shape(mark)) for n, layer in enumerate(layers) if layer.mark_kind == "area"
             for i, (_, _, mark) in enumerate(drawn[n]) if solid(mark) and shows(mark)]
    for n, layer in enumerate(layers) if areas else ():
        for i, (_, name, mark) in enumerate(drawn[n]):
            fronts = [shape for m, j, shape in areas if (m == n and j > i if layer.mark_kind == "area" else m > n)]
            places = _middles(layer, mark) if fronts and shows(mark) else ()
            if places and all(any(front.holds(x, y) for front in fronts) for x, y in places):
                what = f"the {layer.mark_kind} of {name!r}" if layer.color_field else f"a {layer.mark_kind}"
                raise ValueError(f"{what} is hidden behind an area that is drawn after it; make the area see-through "
                                 "with ff.area(fill_opacity=), or change the order")


def _middles(layer: ResolvedLayer, mark: Path | Markers) -> list[tuple[float, float]]:
    """Places in a mark that tell whether it shows: along its edge, but inside it."""
    if isinstance(mark, Markers):
        return [*mark.positions]
    if mark.fill is None:
        return [*chain.from_iterable(line_sides(mark))]
    ends = [*batched(mark.points, 2)]
    if layer.mark_kind == "area":  # its far edge, then its near edge backward
        half = len(ends) // 2
        middles = [[((a + c) / 2.0, (b + d) / 2.0) for (a, b), (c, d) in pairwise(edge)]
                   for edge in (ends[:half], reversed(ends[half:]))]
        return [(a + (c - a) * at, b + (d - b) * at) for (a, b), (c, d) in zip(*middles)
                if math.dist((a, b), (c, d)) > 2 * EDGE_PT for at in (0.05, 0.95)]
    x, y = (sum(at) / len(ends) for at in zip(*ends))
    return [(a + (x - a) * 0.05, b + (y - b) * 0.05) for a, b in ends]


def _check_contrast(layers: Sequence[ResolvedLayer], marks: Sequence[Group], drawn: Sequence[Sequence[Drawn]],
                    symbols: dict[str, Symbol], faces: FaceSet) -> None:
    """Dots and lines get an edge where they need one. Text and rings cannot. The labels of an
    annotation come after the layers."""
    behind = Backdrop()
    for layer, group, shapes in zip_longest(layers, marks, drawn, fillvalue=()):
        for item, t, _, _ in _placed_items(group):
            if isinstance(item, GlyphRun) and item.glyphs:
                color, what = item.fill, f"the text {item.text!r}"
                fix = "give it another color with ff.text(fill=)" if layer else "move it"
                box, n = glyph_run_ink(item, faces.at(item.weight)), len(item.glyphs)
                spots = [_apply(t, box.x0 + (box.x1 - box.x0) * (i + 0.5) / n, (box.y0 + box.y1) / 2.0)
                         for i in range(n)]  # a place for each letter, along the middle of the text
            elif isinstance(item, Markers) and symbols[item.symbol_id].path.fill is None:
                color, what = symbols[item.symbol_id].path.stroke.color, "a ring"
                fix = "use filled dots, which get an edge that shows"
                spots = item.positions
            else:
                continue
            if behind.blends(color, ((spot,) for spot in spots), symbols):
                raise ValueError(f"{what} would not show on what is behind it, which has about the same color; "
                                 f"{fix}, or change the color behind it")
        if layer:
            behind.add(layer, shapes)


def _ink_boxes(group: Group, shapes: dict[str, InkBox], faces: FaceSet) -> Iterator[tuple[InkBox, bool]]:
    """The box around each thing a layer draws, and whether it is text."""
    for item, t, _, _ in _placed_items(group):
        if isinstance(item, Path) and shows(item):
            yield path_ink(item), False
        elif isinstance(item, Markers) and shows(item):
            box = shapes[item.symbol_id]
            yield from ((InkBox(box.x0 + x, box.y0 + y, box.x1 + x, box.y1 + y), False) for x, y in item.positions)
        elif isinstance(item, GlyphRun) and item.glyphs:
            xs, ys = zip(*corners(t, glyph_run_ink(item, faces.at(item.weight))))
            yield InkBox(min(xs), min(ys), max(xs), max(ys)), True


def check_text(groups: list[Group], faces: FaceSet, categories: dict[str, set[str]] | None = None) -> None:
    """Reject text drawn over other text. ``categories`` holds the category labels of an axis,
    by its group id. They also need a visible gap, or neighbors read as one label."""
    boxes = []
    for group in groups:
        for text, polygon in text_boxes(group, faces):
            xs, ys = zip(*polygon)
            boxes.append((text, polygon, (min(xs), min(ys), max(xs), max(ys)), group.id))
    for (a, first, p, home), (b, second, q, other) in combinations(boxes, 2):
        apart = home == other and {a, b} <= (categories or {}).get(home, set())
        gap = _CATEGORY_GAP_PT if apart else 0.0
        if p[2] + gap <= q[0] or q[2] + gap <= p[0] or p[3] + gap <= q[1] or q[3] + gap <= p[1]:
            continue
        if not polygons_have_gap(first, second, gap):
            fix = ("draw them on a date axis with ff.temporal(), or rotate the labels" if apart and _ISO_DATE.fullmatch(a) and _ISO_DATE.fullmatch(b)
                   else "enlarge the figure, shorten the text, rotate the labels, or use fewer categories")
            raise ValueError(f"the text {a!r} would run into {b!r}; {fix}")


def check_brackets(brackets: list[tuple[str | None, Group]], groups: Sequence[Group], faces: FaceSet) -> None:
    """Check each stroke separately so labels can sit between the hooks."""
    labels = [(owner, text, polygon) for owner in groups for text, polygon in text_boxes(owner, faces)]
    for key, group in brackets:
        for item, transform, _, _ in _placed_items(group):
            if not isinstance(item, Path) or not shows(item):
                continue
            stroke = corners(transform, path_ink(item))
            for owner, text, polygon in labels:
                if not polygons_have_gap(stroke, polygon, 0.0):
                    name = f"bracket {key!r}" if key else "a bracket"
                    if owner is group:
                        setting = "text_dx" if item.points[0] == item.points[2] else "text_dy"
                        raise ValueError(f"{name} crosses its own label {text!r}. "
                                         f"Use {setting} to move the label without moving the bracket.")
                    raise ValueError(f"{name} crosses the text {text!r}. "
                                     "Adjust offset_pt, shorten the hooks, or move the label.")


def check_covered(marks: list[Group], chrome: list[Group], symbols: tuple[Symbol, ...], faces: FaceSet) -> None:
    """Reject axis or legend text that a mark or a legend shape is drawn over."""
    shapes = {symbol.id: path_ink(symbol.path) for symbol in symbols}
    texts = [
        (text, polygon, (min(xs), min(ys), max(xs), max(ys)))
        for group in chrome for text, polygon in text_boxes(group, faces)
        for xs, ys in [tuple(zip(*polygon))]
    ]
    for group in (*marks, *(group for group in chrome if group.role == "legend")):
        for item, t, _, clips in _placed_items(group):
            if clips or not isinstance(item, (Path, Markers)):
                continue
            box, spots = (path_ink(item), ((0.0, 0.0),)) if isinstance(item, Path) else (
                shapes[item.symbol_id], item.positions)
            if box.is_empty:
                continue
            for dx, dy in spots:
                shape = corners(t, InkBox(box.x0 + dx, box.y0 + dy, box.x1 + dx, box.y1 + dy))
                xs, ys = zip(*shape)
                x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
                for text, polygon, at in texts:
                    if x1 <= at[0] or at[2] <= x0 or y1 <= at[1] or at[3] <= y0:
                        continue
                    if not polygons_have_gap(shape, polygon, 0.0):
                        what, fix = ("a label", "move it") if group.role == "annotation" else (
                            f"a {group.role}", "make it smaller")
                        raise ValueError(f"{what} is drawn over the text {text!r}; {fix}, "
                                         "widen the scale, or enlarge the figure")
