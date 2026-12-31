"""Where marks that share a place go: stacked, side by side, or spread apart."""

import math
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace
from itertools import pairwise, repeat

from finalfigure.geom import Rect
from finalfigure.resolve.pipeline import ResolvedFigure, ResolvedLayer
from finalfigure.scales.band import BandScale
from finalfigure.spec.data import Column, Table
from finalfigure.spec.nodes import Figure, Layer, LinearScale, TemporalScale
from finalfigure.spec.nodes import BandScale as BandScaleSpec
from finalfigure.spec.transforms import DoseResponse, Summary, Survival

from ._layers import EDGE_PT, bar_sides, drawn_rows, paths
from ._marks import dot_reach

_GROUP_SHARE = 0.8  # of a category's band
_BAR_SHARE = 0.92  # of a bar's place in its group
_SPREAD_SHARE = 0.4  # of the distance between neighboring places, to each side
_DOT_GAP_PT = 0.5
_FOLLOW = ("bar", "point", "segment", "line", "area")


# The place on an axis of each row a layer draws, from a layer, "x" or "y", and a column name.
Places = Callable[[ResolvedLayer, str, str], dict[int, object]]


def arrange(
    fig: Figure, ir1: ResolvedFigure, table: Table, places: Places, axis: Callable[[str], object],
) -> ResolvedFigure:
    """Stack the bars that ask for it, and find the column that sets marks side by side.
    Bars of one category in several colors would hide each other, so they always split. Every
    other layer whose rows have that column follows: a row belongs to the group it names, not
    to the one the layer is colored or split by. ``axis`` gives the scale of "x" or "y"."""
    layers = [_stack(layer, layer.rows(table), ir1, places, keyed=authored.key is not None) if layer.stack else layer
              for authored, layer in zip(fig.layers, ir1.layers, strict=True)]

    def names(layer: ResolvedLayer, group: str) -> bool:
        return any(column.name == group for column in layer.rows(table).columns)

    for bars, plain, stacked in zip(layers, ir1.layers, fig.layers):
        for layer, authored in zip(layers, fig.layers) if bars.stack else ():
            if layer.mark_kind in (*_FOLLOW[1:], "text") and names(layer, bars.color_field):
                _reject_unstacked(layer, authored, layer.rows(table), bars, _base_and_value(plain)[1], stacked, places)

    split = {layer.dodge_field for layer in layers if layer.dodge_field}
    for bar in layers:
        group = bar.color_field
        if bar.mark_kind == "bar" and group and not bar.dodge_field and not bar.stack and (
                _hides_a_bar(bar, bar.rows(table), places) or any(
                    _hides_an_interval(layer, layer.rows(table), group, places)
                    for layer in layers if layer.mark_kind == "segment" and names(layer, group))):
            split.add(group)
    bars = any(layer.mark_kind == "bar" and layer.orient == "h" for layer in layers)
    for n, layer in enumerate(layers):
        if layer.dodge_field is None and layer.mark_kind in _FOLLOW and not layer.stack:
            layer = replace(layer, dodge_field=next((group for group in (layer.color_field, *sorted(split))
                                                     if group in split and names(layer, group)), None))
        if layer.mark_kind == "line" and not (layer.color_field or layer.detail_field):
            layer = replace(layer, detail_field=layer.dodge_field)  # one line for each group
        _reject_joined_rows(fig.layers[n], layer, layer.rows(table))
        layers[n] = layer
    for n, layer in enumerate(layers):
        if layer.mark_kind == "line":
            by = _grouped_by(fig.layers[n])
            summarized = layer.y_field in by and layer.x_field not in by
            layers[n] = _directed(layer, summarized, bars, table, places, axis("x"), axis("y"))
        elif layer.spread:
            layers[n] = replace(layer, spread=_spread_axis(layer.spread, axis("x"), axis("y")))
    return replace(ir1, layers=tuple(layers))


def _directed(
    layer: ResolvedLayer, summarized: bool, bars: bool, table: Table, places: Places, x_axis: object, y_axis: object,
) -> ResolvedLayer:
    """A line runs along x. It can also run down y, when x holds what was measured. Horizontal bars
    and a summary of each y value say so. With categories on y nothing else does, so a line that
    would come out differently needs ``order``, which can name the column of either axis."""
    down = replace(layer, orient="h")

    def follows(field: str, spec: object) -> bool:
        """Whether ``order`` names an axis that does not place values as they are: categories,
        dates, or numbers stored as text. The places set the order then."""
        return layer.order_field == field and (
            isinstance(spec, BandScaleSpec | TemporalScale) or layer.rows(table).column(field).dtype == "str")

    if follows(layer.x_field, x_axis):
        return replace(layer, order_field=None)
    if follows(layer.y_field, y_axis):
        return replace(down, order_field=None)
    if not bars and not summarized and (not isinstance(y_axis, BandScaleSpec) or isinstance(x_axis, BandScaleSpec)):
        return layer
    if layer.order_field:
        return down
    if layer.step or isinstance(x_axis, TemporalScale):
        return layer
    if bars or summarized:
        return down
    names, x, y = paths(layer, layer.rows(table)), places(layer, "x", layer.x_field), places(layer, "y", layer.y_field)
    rank = {level: i for i, level in enumerate(y_axis.levels)}
    found: dict[str, list[tuple[int, object]]] = defaultdict(list)
    for i, value in x.items():
        found[names[i]].append((rank.get(y[i], -1), value))
    if all(len({row for row, _ in path}) == 1 for path in found.values()):
        return down if layer.dodge_field else layer  # each line stays in one category
    if all(map(_runs_one_way, found.values())):
        return down
    raise ValueError(f"the line could follow x or run down the categories on y; map order={layer.x_field!r} or order={layer.y_field!r}")


def _spread_axis(requested: str, x_axis: object, y_axis: object) -> str:
    """Only a single categorical axis identifies the groups without an author's choice."""
    groups = [name for name, spec in (("x", x_axis), ("y", y_axis))
              if isinstance(spec, BandScaleSpec) or isinstance(spec, LinearScale) and spec.named]
    if len(groups) == 1:
        axis = groups[0]
        if requested not in ("auto", axis):
            raise ValueError(f"the groups are on {axis}, so use spread={axis!r} to keep the readings fixed")
        return axis
    if requested == "auto":
        raise ValueError('spread=True needs one categorical axis. Use spread="x" to keep y exact, '
                         'spread="y" to keep x exact, or omit spread to keep both exact.')
    return requested


def _runs_one_way(path: list[tuple[int, object]]) -> bool:
    """Whether a line through categories and values is the same in order of either."""
    rows, values = zip(*sorted(path))
    return len(set(rows)) == len(rows) and list(values) in (sorted(values), sorted(values, reverse=True))


def _grouped_by(authored: Layer) -> tuple[str, ...]:
    """The columns that a layer's summary keeps apart."""
    by = getattr(authored.transforms[-1], "by", None) if authored.transforms else None
    return (by,) if isinstance(by, str) else tuple(by or ())


def _reject_joined_rows(authored: Layer, layer: ResolvedLayer, table: Table) -> None:
    """Refuse a line through groups that a transform kept apart."""
    last = authored.transforms[-1] if authored.transforms else None
    if layer.mark_kind not in ("line", "area") or not isinstance(last, Summary | Survival | DoseResponse):
        return
    along = {layer.x_field, layer.y_field, layer.x2_field, layer.y2_field}
    names = paths(layer, table)
    for by in _grouped_by(authored):
        joined: dict[str, Counter] = defaultdict(Counter)
        for path, own in zip(names, table.column(by).values, strict=True):
            joined[path][own] += 1
        if by not in along and any(len(sizes) > 1 and max(sizes.values()) > 1 for sizes in joined.values()):
            channel = "detail" if layer.color_field and layer.mark_kind == "line" else "color"
            raise ValueError(f"the rows for each {by!r} would join into one path; map {channel}={by!r}")


def _measured_alike(mark: Layer, shown: str, bars: Layer, amount: str) -> bool:
    """Whether a layer shows what the bars show: the same column, a summary of the same readings,
    or those readings. Each is then measured from zero."""
    mine, theirs = (layer.transforms[-1] if layer.transforms else None for layer in (mark, bars))
    if isinstance(theirs, Summary):
        return isinstance(mine, Summary) and mine.value == theirs.value or mine is None and shown == theirs.value
    return shown == amount and type(mine) is type(theirs)


def _reject_unstacked(
    layer: ResolvedLayer, authored: Layer, table: Table, bars: ResolvedLayer, amount: str, stacked: Layer, places: Places,
) -> None:
    """Refuse marks that are not in their own part of a stacked bar, such as those at a group's own
    amount, measured from zero. An interval belongs around the end of its part. Marks at one
    place for every part belong to the whole bar."""
    side, along = ("y", "x") if bars.orient == "h" else ("x", "y")
    base, low, high = (getattr(layer, f"{name}_field") for name in (side, along, f"{along}2"))
    starts, ends, amounts, parts = (bars.table.column(name).values for name in (
        "stack start", "stack end", amount, bars.color_field))
    if base is None or low is None or not any(starts):
        return
    order = "the first name in the legend is at the left" if bars.orient == "h" else "the last name in the legend is at the bottom"
    misaligned = ValueError(
        f"the {layer.mark_kind} positions do not match the parts of the bar for {bars.color_field!r}. "
        f"Since stacked bars stand on each other, add up the values in stack order ({order}) "
        "or leave out stack= to draw the bars side by side.")
    if _measured_alike(authored, low, stacked, amount):
        raise misaligned
    own = {(place, str(parts[i])): (starts[i], ends[i], amounts[i]) for i, place in _base_places(bars, places).items()}
    tops = defaultdict(float)  # the far end of each whole bar, above and below zero
    for (place, _), (_, end, _) in own.items():
        tops[place, end < 0.0] = max(tops[place, end < 0.0], end, key=abs)
    names, first, last = table.column(bars.color_field).values, places(layer, along, low), places(layer, along, high or low)
    marks = defaultdict(list)
    for i, place in places(layer, side, base).items():
        if (place, str(names[i])) in own:
            marks[place].append((*sorted((first[i], last[i])), str(names[i])))
    # One value for each whole bar, repeated for its parts. Equal parts at their own amounts look the same.
    repeated = [len({spot[:2] for spot in found}) == 1 for found in marks.values() if len(found) > 1]
    if repeated and all(repeated) and any(
            abs((near + far) / 2.0 - own[place, name][2]) > 0.02 * max(map(abs, amounts))
            for place, found in marks.items() for near, far, name in found):
        return
    slack = 0.02 * max(map(abs, ends))  # a position may be rounded
    off, outside = [0.0] * 4, None  # how far the marks are from the amount, the share, the end and the middle of each part
    for place, found in marks.items():
        for near, far, name in found:
            start, end, value = own[place, name]
            for n, target in enumerate((value, end - start, end, (start + end) / 2.0)):
                off[n] += abs((near + far) / 2.0 - target)
            low_end, high_end = (end, end) if high else sorted((start, end))
            if not high and end == tops[place, end < 0.0]:  # a label can stand past the end of the whole bar
                low_end, high_end = (-math.inf, high_end) if end < 0.0 else (low_end, math.inf)
            if far < low_end - slack or near > high_end + slack:
                outside = outside or (name, place)
    if min(off[:2]) < min(off[2:3 if high else 4]):
        raise misaligned
    if outside:
        raise ValueError(f"the {layer.mark_kind} layer puts {outside[0]!r} outside its own part of the bar at {outside[1]!r}; "
                         f"in this stack, {order}")


def _base_and_value(layer: ResolvedLayer) -> tuple[str, str]:
    """The fields of a bar's category and of its length."""
    return (layer.y_field, layer.x_field) if layer.orient == "h" else (layer.x_field, layer.y_field)


def _base_places(layer: ResolvedLayer, places: Places) -> dict[int, object]:
    return places(layer, "y" if layer.orient == "h" else "x", _base_and_value(layer)[0])


def _hides_a_bar(layer: ResolvedLayer, table: Table, places: Places) -> bool:
    base, colors = _base_places(layer, places), table.column(layer.color_field).values
    found = defaultdict(set)
    for i, side in bar_sides(layer, table, base).items():
        found[base[i], side].add(str(colors[i]))
    return any(len(names) > 1 for names in found.values())


def _hides_an_interval(layer: ResolvedLayer, table: Table, group: str, places: Places) -> bool:
    """Whether two groups of the column ``group`` have overlapping intervals in one category."""
    if layer.x2_field:
        ends = (("y", layer.y_field), ("x", layer.x_field), ("x", layer.x2_field))
    else:
        ends = (("x", layer.x_field), ("y", layer.y_field), ("y", layer.y2_field))
    base, first, second = (places(layer, *end) for end in ends)
    names = table.column(group).values
    found = defaultdict(list)
    for i, place in base.items():
        found[place].append((*sorted((first[i], second[i])), str(names[i])))
    return any(low < end and name != other for spans in found.values()
               for (_, end, name), (low, _, other) in pairwise(sorted(spans)))


def _stack(layer: ResolvedLayer, table: Table, ir1: ResolvedFigure, places: Places, *, keyed: bool) -> ResolvedLayer:
    """The layer with a start and an end for each bar. The first color ends up farthest out on
    vertical bars, as in the legend, and at the start of horizontal ones."""
    if layer.color_field is None:
        raise ValueError("stacked bars need a color column that names the parts of each bar")
    if layer.dodge_field:
        raise ValueError("stacked bars cannot also sit side by side; remove dodge or stack")
    if layer.baseline:
        raise ValueError("stacked bars start at zero; remove baseline")
    base_field, value_field = _base_and_value(layer)
    base, names = (tuple(map(str, table.column(field).values)) for field in (base_field, layer.color_field))
    values = table.numbers(value_field, "stacked bar")
    rank = {name: i for i, name in enumerate(ir1.sorted_orgs)}
    rows = sorted(drawn_rows(layer, table, ir1.color), key=lambda i: (rank.get(names[i], len(rank)), names[i]),
                  reverse=layer.orient != "h")
    at = _base_places(layer, places)
    parts: dict[tuple[object, bool], list[int]] = defaultdict(list)
    seen: set[tuple[object, str]] = set()
    for i in rows:
        if (at[i], names[i]) in seen:
            raise ValueError(f"two bars share {base[i]!r} and {names[i]!r}; add them up first, "
                             "or summarize repeats with ff.summary()")
        seen.add((at[i], names[i]))
        parts[at[i], values[i] < 0.0].append(i)
    start, end, outer = [0.0] * table.n, [0.0] * table.n, set()
    for members in parts.values():
        total = 1.0
        if layer.stack == "percent":
            if any(values[i] < 0.0 for i in members):
                raise ValueError("percent bars need values of zero or more")
            total = math.fsum(values[i] for i in members) / 100.0
            if not total:
                raise ValueError(f"the parts of {base[members[0]]!r} add up to zero, so they have no percentages")
        for n, i in enumerate(members):
            start[i] = math.fsum(values[j] for j in members[:n]) / total
            end[i] = math.fsum(values[j] for j in members[:n + 1]) / total
        outer.add(next((i for i in reversed(members) if values[i]), members[-1]))
    table = replace(
        # First, so that a data column with the same name cannot replace them.
        table, columns=(Column("stack start", "f64", tuple(start)), Column("stack end", "f64", tuple(end)), *table.columns),
        keys=table.keys if keyed else tuple(f"{a}/{b}" for a, b in zip(base, names)))
    value = {"x_field" if layer.orient == "h" else "y_field": "stack end"}
    return replace(layer, **value, start_field="stack start", outer=frozenset(outer), table=table)


def set_apart(
    ir1: ResolvedFigure, table: Table, x: Callable[[object], float], y: Callable[[object], float],
    x_band: BandScale | None, y_band: BandScale | None, bar_width: float, panel: Rect,
    centers: Sequence[float] = (),
) -> ResolvedFigure:
    """Give each row of a grouped or spread layer its distance from its place, in points, and
    each bar its width, which is ``bar_width`` on an axis without categories. Dots stay
    inside ``panel``. ``centers`` are the places of the groups that a box or violin plot names
    on a number axis."""
    band = x_band or y_band
    across = "shift_x" if x_band is not None or y_band is None else "shift_y"
    split = [layer for layer in ir1.layers if layer.dodge_field]
    slots: dict[str, float] = {}
    slot = _GROUP_SHARE * band.bandwidth if band else 0.0
    if split:
        if band is None:
            raise ValueError("groups can sit side by side only on an axis of categories; "
                             "remove dodge, or use ff.band(...)")
        if len({layer.dodge_field for layer in split}) > 1:
            raise ValueError("every layer must be split by the same column, got "
                             + ", ".join(sorted({repr(layer.dodge_field) for layer in split})))
        columns = [layer.rows(table).column(layer.dodge_field) for layer in split]
        for layer, column in zip(split, columns):
            if any(not str(column.values[i]) for i in drawn_rows(layer, layer.rows(table), ir1.color)):
                raise ValueError(f"the dodge column {layer.dodge_field!r} has a blank value; fill it in or drop the row")
        names = {str(value) for column in columns for value in column.values} - {""}
        order = ir1.sorted_orgs if names <= set(ir1.sorted_orgs) else columns[0].in_order(names)
        size = max((layer.bar_size for layer in split if layer.mark_kind == "bar"), default=0.0)
        slot = size / _BAR_SHARE if size else slot / len(order)
        if slot * len(order) > band.bandwidth + 1e-9:
            raise ValueError(f"{len(order)} bars of {size:g}pt do not fit the {band.bandwidth:.1f}pt category band")
        slots = {name: (i - (len(order) - 1) / 2.0) * slot for i, name in enumerate(order)}

    layers = []
    for layer in ir1.layers:
        rows = layer.rows(table)
        if layer.dodge_field:
            names = rows.column(layer.dodge_field).values
            layer = replace(layer, **{across: tuple(slots.get(str(name), 0.0) for name in names)})
        if layer.mark_kind == "bar" and band:
            size = layer.bar_size or (slot * _BAR_SHARE if layer.dodge_field else _GROUP_SHARE * band.bandwidth)
            if size > band.bandwidth + 1e-9:
                raise ValueError(f"bar size {size!r}pt does not fit the {band.bandwidth:.3f}pt category band")
            layer = replace(layer, bar_size=size)
        elif layer.mark_kind == "bar":
            layer = replace(layer, bar_size=layer.bar_size or bar_width)
        layers.append(layer)

    places: list[tuple[ResolvedLayer, dict[int, float]]] = []
    for layer in layers:
        if sina := layer.placed:
            columns = (layer.rows(table).column(name).values for name in ("row", "place", "level"))
            places.append((replace(layer, x_field=sina.by, y_field=sina.value, table=None, spread="x"), {
                row: x(at) - x(float(sina.levels.index(level))) for row, at, level in zip(*columns)}))
    for dots, reach in spread_dots(layers, table, ir1):
        if dots.spread == "x":
            offsets = _offsets(dots, reach, table, ir1, x, y, panel.x, panel.w, slot, centers)
        else:
            height = _GROUP_SHARE * y_band.bandwidth if x_band and y_band else slot
            offsets = _offsets(dots, reach, table, ir1, y, x, panel.y, panel.h, height, ())
        places.append((dots, offsets))
    for n, layer in enumerate(layers):
        own = [place for place in places if not layer.placed and same_rows(layer, place[0], table)]
        if layer.mark_kind == "segment" and own:
            ends = {layer.x_field, layer.x2_field} if layer.x2_field else {layer.y_field, layer.y2_field}
            own = [place for place in own if spread_fields(place[0])[1] in ends] or own
            if len(own) > 1:
                names = " or ".join(repr(spread_fields(dots)[1]) for dots, _ in own)
                raise ValueError(f"the intervals could belong to the dots of {names}, which are spread "
                                 "differently. Spread only one set of dots.")
        if own:
            dots, offsets = own[0]
            across = "shift_" + dots.spread
            shift = getattr(layer, across) or repeat(0.0, layer.rows(table).n)
            layers[n] = replace(layer, **{across: tuple(offsets.get(i, at) for i, at in enumerate(shift))})
    return replace(ir1, layers=tuple(layers))


def _offsets(
    dots: ResolvedLayer, reach: dict[int, float], table: Table, ir1: ResolvedFigure,
    along: Callable[[object], float], up: Callable[[object], float],
    low: float, length: float, slot: float, centers: Sequence[float],
) -> dict[int, float]:
    def shown(place: float) -> bool:
        return low - EDGE_PT <= place <= low + length + EDGE_PT

    rows = dots.rows(table)
    groups, readings = (rows.column(field).values for field in spread_fields(dots))
    shift = getattr(dots, "shift_" + dots.spread) or (0.0,) * rows.n
    spots = {i: along(groups[i]) + shift[i] for i in sorted(reach)}
    drawn = [i for i, spot in spots.items() if shown(spot)]
    at, radii = [spots[i] for i in drawn], [reach[i] for i in drawn]
    if slot:
        rooms = [slot / 2.0] * len(at)
    else:
        near = (*centers, *map(along, neighbors(dots, ir1.layers, table, ir1.color)))
        rooms = spread_rooms(at, filter(shown, near))
    limits = [(min(free, place - low), min(free, low + length - place))
              for place, free in zip(at, map(slack, rooms, radii))]
    # When both axes hold categories, dodge can already have separated the dots on the other axis.
    other, sign = (dots.shift_y, -1) if dots.spread == "x" else (dots.shift_x, 1)
    values = [sign * (up(readings[i]) + (other[i] if other else 0.0)) for i in drawn]
    moved = spread(at, values, identities(dots, rows, drawn), radii, limits)
    return {i: shift[i] + move for i, move in zip(drawn, moved)}


def spread_fields(layer: ResolvedLayer) -> tuple[str, str]:
    """The group column, then the reading that must stay fixed."""
    return (layer.x_field, layer.y_field) if layer.spread == "x" else (layer.y_field, layer.x_field)


def spread_dots(
    layers: Sequence[ResolvedLayer], table: Table, ir1: ResolvedFigure,
) -> list[tuple[ResolvedLayer, dict[int, float]]]:
    """The rows that each point layer sets apart, once however many layers draw
    them, and the reach of the largest dot or ring drawn for each row."""
    found: list[tuple[ResolvedLayer, dict[int, float]]] = []
    for layer in layers:
        if layer.spread and not any(same_rows(layer, dots, table) for dots, _ in found):
            reach: dict[int, float] = {}
            for other in layers:
                if other.mark_kind == "point" and same_rows(other, layer, table):
                    if other.spread and other.spread != layer.spread:
                        raise ValueError("dots at the same positions must spread along the same axis")
                    for i in drawn_rows(other, other.rows(table), ir1.color):
                        reach[i] = max(reach.get(i, 0.0), dot_reach(other, ir1.theme))
            found.append((layer, reach))
    return found


def same_rows(layer: ResolvedLayer, dots: ResolvedLayer, table: Table) -> bool:
    """Whether a layer draws the rows of spread dots at the same places, so that its marks move
    with them: a line between two readings of a patient, a reading's interval, or a ring."""
    place, reading = spread_fields(dots)
    if layer.mark_kind == "segment":
        fixed = ("x", layer.x_field) if layer.y2_field else ("y", layer.y_field)
        if fixed != (dots.spread, place):
            return False
    elif layer.mark_kind not in ("line", "point") or (layer.x_field, layer.y_field) != (dots.x_field, dots.y_field):
        return False
    own, other = ({column.name: column.values for column in one.rows(table).columns} for one in (layer, dots))
    if own.get(reading) != other[reading] or [*map(str, own.get(place, ()))] != [*map(str, other[place])]:
        return False  # compared as text, because over .sina() the group 1 is read as the name "1"
    return layer.mark_kind != "segment" or _of_each_row(layer, layer.rows(table), place, reading)


def _of_each_row(layer: ResolvedLayer, table: Table, base: str, value: str) -> bool:
    """Whether intervals belong to the readings in the column ``value``. An interval that is the
    same for different readings belongs to their group."""
    own = {column.name: column.values for column in table.columns}
    ends = zip(*(own[name] for name in (layer.x_field, layer.y_field, layer.x2_field, layer.y2_field) if name))
    groups = own.get(layer.dodge_field) or repeat("")
    found: dict[tuple[object, object], list[tuple[object, object]]] = defaultdict(list)
    for place, group, reading, end in zip(own[base], groups, own[value], ends):
        found[place, group].append((reading, end))
    varied = [rows for rows in found.values() if len({reading for reading, _ in rows}) > 1]
    return not varied or any(len({end for _, end in rows}) > 1 for rows in varied)


def identities(layer: ResolvedLayer, table: Table, rows: Sequence[int]) -> list[tuple[str, str]]:
    """What sets equal readings apart: their group first, because without a key column the
    row key is only a position in the table."""
    groups = table.column(layer.color_field).values if layer.color_field else ("",) * table.n
    return [(str(groups[i]), str(table.keys[i])) for i in rows]


def neighbors(layer: ResolvedLayer, layers: Sequence[ResolvedLayer], table: Table, color: dict) -> list[object]:
    """The group positions of every layer that reads the same column, so that spread dots stay clear
    of a group they have no dots in. The points of a fitted curve are not groups."""
    field, _ = spread_fields(layer)
    return [value for other in layers if getattr(other, layer.spread + "_field") == field
            for rows in [other.rows(table)] for values in [rows.column(field).values]
            for value in [values[i] for i in drawn_rows(other, rows, color)]
            if other is layer or not other.fitted]


def spread_rooms(places: Sequence[float], near: Iterable[float]) -> list[float]:
    """The room to each side of ``places``, with groups at ``near``."""
    spots = sorted({round(place, 6) for place in (*places, *near)})
    gaps = [math.inf, *(b - a for a, b in pairwise(spots)), math.inf]
    room = {spot: min(gaps[i:i + 2]) * _SPREAD_SHARE for i, spot in enumerate(spots)}
    return [room[round(place, 6)] for place in places]


def slack(room: float, radius: float) -> float:
    """How far a dot may move in the ``room`` beside its place. One too large for the room still
    moves a little, so that no dot hides another."""
    return max(room - radius, room / 2.0)


def spread(
    places: Sequence[float], values: Sequence[float], keys: Sequence[tuple[str, str]], radii: Sequence[float],
    limits: Sequence[tuple[float, float]] = (),
) -> list[float]:
    """How far to move each dot sideways so that dots at one place do not overlap. Each goes
    to the nearest free spot. ``limits`` holds the most each may move to the left and right. A
    place with too many dots is squeezed to fit, so they overlap there."""
    groups: dict[float, list[int]] = defaultdict(list)
    for i, place in enumerate(places):
        groups[round(place, 6)].append(i)
    moved = [0.0] * len(places)
    for members in groups.values():
        placed: list[int] = []
        widest = max(radii[i] for i in members)
        share = 1.0
        for i in sorted(members, key=lambda i: (values[i], keys[i])):
            blocked = []
            for other in reversed(placed):
                apart = values[i] - values[other]
                if apart >= radii[i] + widest + _DOT_GAP_PT:
                    break
                size = radii[i] + radii[other] + _DOT_GAP_PT
                if apart < size:
                    reach = math.sqrt(size**2 - apart**2)
                    blocked.append((moved[other] - reach, moved[other] + reach))
            left, right = limits[i] if limits else (math.inf, math.inf)
            # Past its limit a dot goes to the side that has to be squeezed less.
            strain, move, side = min((
                (max(move / limit if limit > 0.0 else math.inf, 1.0) if move else 1.0, move, side)
                for side, move, limit in ((1, _free(blocked), right), (-1, _free([(-b, -a) for a, b in blocked]), left))
            ), key=lambda choice: choice[:2])
            moved[i] = side * move
            share = min(share, 1.0 / strain)
            placed.append(i)
        for i in members:
            moved[i] *= share
    return moved


def _free(blocked: list[tuple[float, float]]) -> float:
    """The nearest spot at or right of zero that no interval covers."""
    at = 0.0
    for low, high in sorted(blocked):
        if low + 1e-9 < at < high - 1e-9:
            at = high
    return at
