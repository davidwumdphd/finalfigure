"""The resolve steps every figure shares: tables, then layers with their fields, colors
and titles looked up."""

import math
import re
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from finalfigure._errors import message
from finalfigure.fonts import FaceSet
from finalfigure.geom import RGB, Document, Rect
from finalfigure.ink import page_overflow, text_past_page
from finalfigure.layout import PanelReport, PanelRequest
from finalfigure.layout import _TARGET_EPS_PT, _available_insets
from finalfigure.spec.channels import Field, Value
from finalfigure.spec.data import Table, build_layer_table, with_keys
from finalfigure.spec.nodes import (
    Arc,
    Area,
    Bar,
    BandScale as BandScaleSpec,
    Bin,
    BoxStats,
    CategoricalScale,
    ContourTransform,
    Density,
    DoseResponse,
    FacetGrid,
    Figure,
    Layer,
    Line,
    LinearScale,
    LogScale,
    Mark,
    Point,
    Regress,
    Sina,
    Rule,
    Segment,
    SequentialScale,
    SigBracket,
    Smooth,
    Summary,
    Survival,
    Text,
    first_row_layer,
)
from finalfigure.spec.nodes import RectXY as RectXYMark
from finalfigure.theme import ResolvedTheme, hex_rgb

# When text beside the plot has the room it needs, and how often to widen it.
_TOL = 0.5
_MAX_PASSES = 4


class PanelTargetUnsupported(ValueError):
    """This kind of figure cannot put its plot at a requested place. Raised outside
    ``_run``, so that a page row can tell it from a failure."""


class ResolveError(Exception):
    """A step failed. Names the step and the figure; the cause is attached."""

    def __init__(self, stage: str, figure_id: str) -> None:
        super().__init__(f"while {stage} in figure {figure_id!r}")
        self.stage = stage
        self.figure_id = figure_id

    def __str__(self) -> str:
        where = super().__str__()
        return f"{where}: {message(self.__cause__)}" if self.__cause__ else where


def _run[*Args, Result](
    stage: str,
    figure_id: str,
    fn: Callable[[*Args], Result],
    *args: *Args,
) -> Result:
    try:
        return fn(*args)
    except ResolveError:
        raise
    except Exception as cause:  # noqa: BLE001 - re-wrapped with cause preserved
        raise ResolveError(stage, figure_id) from cause


def audit_page_ink(doc: Document, faces: FaceSet, subject: str, advice: str) -> None:
    """Raise if anything is drawn past the edge of the page, and name the text farthest out."""
    sides = ", ".join(
        f"{side}={amount:.3f}pt"
        for side, amount in zip(
            ("left", "top", "right", "bottom"), page_overflow(doc, faces=faces), strict=True,
        )
        if amount > 1e-9
    )
    if sides:
        name = text_past_page(doc, faces)
        found = f" with {name}" if name else ""
        raise ValueError(f"{subject} ink extends outside the physical page ({sides}){found}; {advice}")


# --- IR1 -------------------------------------------------------------------

@dataclass(frozen=True)
class ResolvedLayer:
    """One layer with its columns and settings looked up. Each mark reads what it needs."""

    mark_kind: str
    r: float = 0.0
    x_field: str | None = None
    y_field: str | None = None
    color_field: str | None = None
    baseline: float = 0.0
    bar_size: float = 0.0  # 0: the full band
    corner_radius: float = 0.0
    round_end: str = ""
    orient: str = ""  # "h": horizontal bars, or a line that follows the categories on y
    width: float = 0.0
    detail_field: str | None = None
    order_field: str | None = None
    series_width: tuple[tuple[str, float], ...] = ()
    series_r: tuple[tuple[str, float], ...] = ()
    fill: str = ""
    fill_opacity: float | None = None  # None: the theme's, or opaque
    shape: str = ""
    stroke_color: str = ""
    stroke_width: float | None = 0.0  # None follows the theme
    hollow: bool = False
    solid: bool = False  # filled even in a theme of open dots, because another layer's are hollow
    # Constant positions: a number, or a level of a band scale.
    x_const: float | str | None = None
    y_const: float | str | None = None
    x2_const: float | str | None = None
    y2_const: float | str | None = None
    hook: float = 0.0
    hook_unit: str = "data"
    offset_pt: float = 0.0
    text_content: str = ""
    text_field: str | None = None
    text_format: str = ""
    dx: float = 0.0
    dy: float = 0.0
    align: str = "center"
    text_size: float = 0.0  # 0: the theme's label size
    text_weight: int = 400
    text_angle: float = 0.0
    mark_key: str | None = None
    dash: tuple[float, ...] = ()
    color: str = ""  # "": the theme's ink
    opacity: float | None = None
    stroke_opacity: float | None = None
    x2_field: str | None = None
    y2_field: str | None = None
    theta_field: str | None = None
    theta2_field: str | None = None
    stack: str = ""
    start_field: str | None = None  # where each stacked bar starts
    outer: frozenset[int] = frozenset()  # the rows at the end of a stack
    cap: float = 0.0
    step: bool = False
    dodge_field: str | None = None  # splits a category into marks side by side
    spread: str = ""  # "auto" becomes "x" or "y" when the axes are known
    # Each row's distance from its place, in points.
    shift_x: tuple[float, ...] = ()
    shift_y: tuple[float, ...] = ()
    table: Table | None = None  # set when the layer has its own rows or keys
    fitted: bool = False  # its places are computed numbers, which no category names
    binned: bool = False  # its bars show the counts of a histogram
    placed: Sina | None = None  # set when its dots are rows of the data that .sina() has placed

    def rows(self, shared: Table) -> Table:
        return shared if self.table is None else self.table

    @property
    def physical_bracket(self) -> bool:
        return self.mark_kind == "sig_bracket" and (self.offset_pt != 0 or self.hook_unit == "pt")


@dataclass(frozen=True)
class ResolvedFigure:  # IR1
    figure_id: str
    width_pt: float
    height_pt: float
    theme: ResolvedTheme
    layers: tuple[ResolvedLayer, ...]
    sorted_orgs: tuple[str, ...]
    color: dict
    x_title: str
    y_title: str
    color_field: str = ""  # the column that names the groups


# --- pass 2 (build tables) -------------------------------------------------


def _p2_build_table(fig: Figure, root: Path) -> Table:
    layers = fig.layers
    if not layers:
        raise ValueError("figure must contain at least one layer before resolve")
    base = first_row_layer(layers)
    # Every other key names a mark, or a column of a transformed layer's own rows. An area's
    # key names the area, and also sets the row keys if it is a column.
    table = build_layer_table(fig.data, None, root)
    if base is None or isinstance(base.mark, Area) and base.key not in {column.name for column in table.columns}:
        return table
    return with_keys(table, base.key)


def _p2t_layer_tables(fig: Figure, base: Table) -> tuple[Table | None, ...]:
    """One table per layer: None for a layer that reads the shared rows and keys.

    A key names a column of those rows; without one, the last transform's own key column is
    used. An Area's key names its mark instead, as does the key of an unsplit Line in an
    older saved spec without ``path_id``.
    """
    from finalfigure.spec.transforms import _TransformInput, default_key_column  # noqa: PLC0415

    source = _TransformInput(base, logs=tuple(isinstance(fig.scales.get(axis), LogScale) for axis in "xy"))
    tables: list[Table | None] = []
    for index, lyr in enumerate(fig.layers):
        transforms = tuple(lyr.transforms)
        if not transforms:
            row_text = isinstance(lyr.mark, Text) and "text" in lyr.channels and not isinstance(fig.layout, FacetGrid)
            own_key = lyr.key is not None and (row_text or not isinstance(lyr.mark, (Rule, Text, SigBracket, Area)))
            keyed = with_keys(base, lyr.key) if own_key else None
            tables.append(keyed if keyed is not None and keyed.keys != base.keys else None)
            continue
        if isinstance(lyr.mark, (Rule, Text, SigBracket)):
            raise ValueError(
                f"layer {index} ({type(lyr.mark).__name__}) declares "
                "transforms, but Rule/Text/SigBracket layers take only "
                "Value-constant channels and never read a derived table; "
                "remove the transforms or use a data-bound mark"
            )
        # The key of a simple line without path_id is the line's name in older specs.
        names_line = (isinstance(lyr.mark, Line) and lyr.channels.keys() == {"x", "y"}
                      and lyr.path_id is None)
        names_mark = lyr.key is None or names_line or isinstance(lyr.mark, Area)
        key_field = default_key_column(transforms[-1]) if names_mark else lyr.key
        tables.append(with_keys(source.run(transforms), key_field))
    return _name_groups(fig, base, tables)


def _name_groups(fig: Figure, base: Table, tables: list[Table | None]) -> tuple[Table | None, ...]:
    """Read a group column as names wherever a box, sina or violin plot sets the x axis.

    Those plots put their groups at 0, 1, 2, so another layer's group 1 would otherwise be
    drawn at position 1, under a different group's name.
    """
    spots: dict[str, dict[str, float]] = defaultdict(dict)
    taken: dict[tuple[str, float], str] = {}
    for transform in (t for lyr in fig.layers for t in lyr.transforms if _places_groups(t)):
        places = ({transform.level: transform.center} if isinstance(transform, Density)
                  else {level: float(i) for i, level in enumerate(transform.levels)})
        spots[transform.by].update(places)
        for level, place in places.items():
            if (other := taken.setdefault((transform.by, place), level)) != level:
                raise ValueError(f"two layers draw different groups of {transform.by!r} at one place, {other!r} and "
                                 f"{level!r}; give them the same levels in the same order")
    for column in base.columns:
        if column.name in spots and (extra := sorted({str(value) for value in column.values} - set(spots[column.name]))):
            raise ValueError(f"column {column.name!r} has the group {extra[0]!r}, which is not one of the plot's "
                             f"levels {list(spots[column.name])}; add it to them, or remove its rows")
    scale = fig.scales.get("x")
    named = isinstance(scale, LinearScale) and scale.named
    out: list[Table | None] = []
    for lyr, own in zip(fig.layers, tables, strict=True):
        encodings = [enc for name, enc in lyr.channels.items() if name in ("x", "x2")]
        used = {_field_name(enc) for enc in encodings if not isinstance(enc, Value)} & spots.keys()
        if any(map(_places_groups, lyr.transforms)):
            used = set()
        table = own or base
        if used and named:
            own = replace(table, columns=tuple(
                replace(column, dtype="str", values=tuple(map(str, column.values)), levels=tuple(spots[column.name]))
                if column.name in used else column for column in table.columns))
        out.append(own)
        if named:
            for value in (enc.v for enc in encodings if isinstance(enc, Value) and isinstance(enc.v, (int, float))):
                for label, tick in zip(scale.tick_labels, scale.ticks, strict=True):
                    if tick != value and _is_number(label, value):
                        raise ValueError(f"x={value!r} is the place of another group than {label!r}; "
                                         f"to mean the group, write its name as text: ff.val({label!r})")
            continue
        # Another x scale does not know the names, so each group must already have its position.
        given = [(spots[name], value) for name in used for value in table.column(name).values]
        given += [(places, enc.v) for enc in encodings if isinstance(enc, Value) and isinstance(enc.v, str)
                  for places in spots.values()]
        for places, value in given:
            if str(value) in places and not _is_number(value, places[str(value)]):
                raise ValueError(
                    f"the plot draws group {str(value)!r} at {places[str(value)]:g}, but this x scale does not name it. "
                    "To show other group names, change them in the data and in levels, and leave the x scale out")
    return tuple(out)


def _is_number(value: object, number: float) -> bool:
    try:
        return float(value) == number
    except ValueError:
        return False


def _is_curve(transform: object) -> bool:
    return (isinstance(transform, (Regress, DoseResponse, Survival)) or isinstance(transform, Smooth) and transform.method == "loess"
            or isinstance(transform, Density) and transform.output == "density")


def _places_groups(transform: object) -> bool:
    return isinstance(transform, (BoxStats, Sina)) or isinstance(transform, Density) and transform.output == "violin_edges"


# --- pass 1 (resolve spec + theme -> IR1) ----------------------------------


_POSITIONS = ("x", "y", "x2", "y2")
_CHANNELS: dict[type[Mark], tuple[str, ...]] = {
    Point: ("x", "y", "color", "dodge"),
    Line: ("x", "y", "color", "detail", "order", "dodge"),
    Bar: ("x", "y", "color", "dodge"),
    Area: ("x", "y", "x2", "y2", "color"),
    Segment: ("x", "y", "x2", "y2", "color", "dodge"),
    RectXYMark: ("x", "y", "x2", "y2", "color"),
    Arc: ("x", "y", "theta", "theta2", "color"),
    Text: ("x", "y", "text", "color"),
    SigBracket: ("x", "y", "x2", "y2"),
}


def _reject_unread_channels(mark: Mark, channels: dict) -> None:
    accepted = _CHANNELS.get(type(mark))
    unread = sorted(set(channels) - set(accepted)) if accepted else []
    if unread:
        hint = " To draw one line per group, use detail=." if "group" in unread else ""
        raise ValueError(
            f"{type(mark).__name__} does not use {', '.join(map(repr, unread))}; "
            f"it accepts {', '.join(accepted)}.{hint}"
        )


def _resolve_one_layer(fig: Figure, table: Table,
                       mark: Mark, channels: dict, key: str | None = None,
                       layer_table: Table | None = None,
                       path_id: str | None = None) -> ResolvedLayer:
    """``layer_table`` holds the layer's own rows, if it has a transform or its own keys."""
    _reject_unread_channels(mark, channels)
    if isinstance(mark, Rule):
        return _rule_layer(mark, channels, key)
    if isinstance(mark, Text):
        return _text_layer(mark, channels, isinstance(fig.layout, FacetGrid), layer_table)
    if isinstance(mark, SigBracket):
        return _bracket_layer(mark, channels, key)

    name = "rect_xy" if isinstance(mark, RectXYMark) else type(mark).__name__.lower()
    needed = {Arc: ("x", "y", "theta", "theta2"), RectXYMark: ("x", "x2", "y", "y2")}.get(type(mark), ("x", "y"))
    missing = [channel for channel in needed if channel not in channels]
    if missing:
        raise TypeError(f"{name} needs a column for {', '.join(needed)}; missing {missing}")
    fields = {f"{channel}_field": _field_name(value) for channel, value in channels.items()}
    if layer_table is not None:
        table = layer_table

    if isinstance(mark, Point):
        return ResolvedLayer(
            "point", mark.r, **fields, table=layer_table, fill=mark.fill, shape=mark.shape,
            series_r=tuple(mark.series_r.items()),
            stroke_color=mark.stroke_color, stroke_width=mark.stroke_width,
            hollow=mark.hollow, opacity=mark.opacity, spread="auto" if mark.spread is True else mark.spread or "",
        )
    if isinstance(mark, Arc):
        return ResolvedLayer(
            "arc", mark.radius, **fields, table=layer_table, stroke_color=mark.stroke_color,
            stroke_width=mark.stroke_width, fill_opacity=mark.fill_opacity,
        )
    if isinstance(mark, RectXYMark):
        return ResolvedLayer(
            "rect_xy", **fields, table=layer_table, width=mark.stroke_width, fill=mark.fill,
            corner_radius=mark.corner_radius, round_end=mark.round_end,
            fill_opacity=mark.fill_opacity, stroke_opacity=mark.stroke_opacity,
        )
    if isinstance(mark, Segment):
        # y2 makes it vertical and x2 horizontal.
        if ("x2" in channels) == ("y2" in channels):
            raise TypeError(
                "segment needs one second endpoint: y2 (vertical) or x2 (horizontal); "
                f"got {sorted(channels)}"
            )
        return ResolvedLayer(
            "segment", **fields, table=layer_table, width=mark.width, color=mark.ink,
            dash=tuple(mark.dash), opacity=mark.opacity, cap=mark.cap,
        )
    if isinstance(mark, Bar):
        # A declared band wins. Otherwise numbers on x and text on y make bars horizontal.
        x, y = (table.column(fields[name]) for name in ("x_field", "y_field"))
        horizontal = isinstance(fig.scales.get("y"), BandScaleSpec) or (
            "y" not in fig.scales and not isinstance(fig.scales.get("x"), BandScaleSpec)
            and x.dtype in {"f64", "i64"} and not x.levels and (y.dtype == "str" or bool(y.levels)))
        return ResolvedLayer(
            "bar", **fields, table=layer_table, orient="h" if horizontal else "",
            baseline=mark.baseline, fill=mark.fill, bar_size=mark.size,
            corner_radius=mark.corner_radius, fill_opacity=mark.fill_opacity,
            stroke_opacity=mark.stroke_opacity, stack=mark.stack,
        )
    if isinstance(mark, Line):
        if "order" in channels and fields["order_field"] not in (fields["x_field"], fields["y_field"]):
            table.numbers(fields["order_field"], "Line order")
        # A simple, colorless line on transformed rows used its row key as its name in older specs.
        named_by_key = layer_table is not None and channels.keys() == {"x", "y"} and path_id is None
        return ResolvedLayer(
            "line", **fields, table=layer_table, width=mark.width,
            series_width=tuple(mark.series_width.items()),
            color=mark.ink, dash=tuple(mark.dash),
            opacity=mark.opacity, step=mark.step,
            mark_key=key if named_by_key else path_id,
        )
    if "x2" in channels and "y2" in channels:
        raise TypeError("area takes ONE ribbon endpoint axis: y+y2 over x or x+x2 over y, not both")
    if ("x2" in channels or "y2" in channels) and mark.baseline != 0.0:
        raise ValueError("area baseline must remain 0.0 when x2 or y2 defines a ribbon")
    if mark.step and "x2" in channels:
        raise ValueError("a step area needs its values on y; use y and y2")
    return ResolvedLayer(
        "area", **fields, table=layer_table, baseline=mark.baseline, fill=mark.fill,
        fill_opacity=mark.fill_opacity, mark_key=key, step=mark.step,
    )


def _rule_layer(mark: Rule, channels: dict, key: str | None) -> ResolvedLayer:
    """A line across the whole plot. ``key`` names it, so a figure can have several."""
    channel = next(iter(channels), None)
    if len(channels) != 1 or channel not in ("x", "y") or not isinstance(channels[channel], Value):
        raise TypeError(
            "rule needs exactly one channel, x=Value (vertical) or "
            f"y=Value (horizontal); got {sorted(channels)}"
        )
    constant = _constant(channels[channel])
    if not isinstance(constant, str) and not math.isfinite(constant):
        raise ValueError(f"rule {channel}=Value constant must be finite")
    return ResolvedLayer(
        "rule", **{f"{channel}_const": constant}, width=mark.width, mark_key=key,
        dash=tuple(mark.dash), color=mark.color, opacity=mark.opacity,
    )


def _text_layer(mark: Text, channels: dict, faceted: bool, table: Table | None) -> ResolvedLayer:
    """Fixed text at one place, or a label per row."""
    x, y = channels.get("x"), channels.get("y")
    if "text" in channels:
        if not isinstance(y, Field):
            raise ValueError("a text column needs a y column")
        if not faceted and x is not None:
            raise ValueError("omit x for a value column beside a single plot, or use .facet() for row text at x")
        if mark.content or mark.id or mark.angle:
            raise ValueError("row text cannot have content, an id or an angle")
        if mark.format and not re.fullmatch(r"(?:\.[0-9]{1,2})?[efg%]", mark.format):
            raise ValueError("row text format must be numeric, for example '.2f' or '.0%'")
    elif mark.format:
        raise ValueError("text format requires a text field")
    elif "color" in channels:
        raise ValueError("text with fixed content does not use a color column; set ff.text(fill=...)")
    elif not isinstance(x, Value) or not isinstance(y, Value):
        raise TypeError(f"text mark x/y channels must be Value constants, got {x!r}, {y!r}")
    places = {
        f"{name}_const" if isinstance(value, Value) else f"{name}_field":
            _constant(value) if isinstance(value, Value) else _field_name(value)
        for name, value in channels.items() if name in ("x", "y")
    }
    names = {f"{name}_field": _field_name(channels[name]) for name in ("text", "color") if name in channels}
    return ResolvedLayer(
        "text", **places, **names, table=table, text_format=mark.format, text_content=mark.content,
        dx=mark.dx, dy=mark.dy, align=mark.align, fill=mark.fill,
        text_size=mark.size, text_weight=mark.weight, text_angle=mark.angle,
    )


def _bracket_layer(mark: SigBracket, channels: dict, key: str | None) -> ResolvedLayer:
    """A bracket at one x, from y to y2, or at one y, from x to x2."""
    for name, value in channels.items():
        if not isinstance(value, Value):
            raise TypeError(f"sig_bracket channel {name!r} must be a Value constant, got {value!r}")
    if channels.keys() not in ({"x", "y", "y2"}, {"x", "y", "x2"}):
        raise TypeError(
            "sig_bracket needs x + y/y2 (vertical) or y + x/x2 "
            f"(horizontal); got {sorted(channels)}"
        )
    at = "x" if "y2" in channels else "y"
    if isinstance(channels[at].v, str):
        raise ValueError(f"a sig_bracket sits at a number on the {at} axis, so that its hooks "
                         f"have a length; got {at}={channels[at].v!r}")
    return ResolvedLayer(
        "sig_bracket", **{f"{name}_const": _constant(value) for name, value in channels.items()},
        hook=mark.hook, hook_unit=mark.hook_unit, offset_pt=mark.offset_pt,
        width=mark.width, color=mark.ink, mark_key=key,
        text_content=mark.text, text_size=mark.text_size, text_weight=mark.text_weight,
        dx=mark.text_dx, dy=mark.text_dy, fill=mark.text_fill,
    )


def _constant(value: Value) -> str | float:
    """A level of a band scale, or a number."""
    return value.v if isinstance(value.v, str) else float(value.v)


def _p1_resolve_spec(fig: Figure, table: Table, theme: ResolvedTheme,
                     layer_tables: tuple[Table | None, ...]) -> ResolvedFigure:
    layers = tuple(
        replace(_resolve_one_layer(fig, table, lyr.mark, _path_channels(lyr),
                                   lyr.key, layer_table=tbl, path_id=lyr.path_id),
                fitted=any(map(_is_curve, lyr.transforms)), binned=any(isinstance(t, Bin) for t in lyr.transforms),
                placed=next((t for t in lyr.transforms if isinstance(t, Sina) and len(lyr.transforms) == 1), None))
        for lyr, tbl in zip(fig.layers, layer_tables, strict=True)
    )
    # The groups come from the first layer with a color column, because the order of the
    # layers only says what is drawn on top. Areas supply them only when nothing else does, and
    # a layer without a named group never does.
    if any(layer.hollow for layer in layers):
        layers = tuple(replace(layer, solid=not layer.hollow) for layer in layers)

    def blank(layer: ResolvedLayer) -> bool:
        return layer.color_field is not None and not any(map(str, layer.rows(table).column(layer.color_field).values))

    levels: tuple[str, ...] = ()
    colored = [layer for layer in layers if layer.color_field and not (layer.mark_kind == "area" and layer.fill)]
    base = min(colored, key=lambda layer: (blank(layer), layer.mark_kind == "area"), default=None)
    if base is not None and not isinstance(fig.scales.get("color"), SequentialScale):
        levels = _color_levels(fig, base.rows(table), base.color_field)
    _reject_undrawn_rows(fig, table, layers, levels)
    drawn = [own for own, layer in zip(fig.layers, layers, strict=True) if not blank(layer)]
    x_title, y_title = _axis_titles(fig, drawn, next(("x" if layer.orient == "h" else "y" for layer in layers if layer.stack == "percent"), ""))
    return ResolvedFigure(
        figure_id=fig.id,
        width_pt=fig.size.width_pt(),
        height_pt=fig.size.height_pt(),
        theme=theme,
        layers=layers,
        sorted_orgs=levels,
        color=_org_color_map(fig, levels, theme) if levels else {},
        x_title=x_title,
        y_title=y_title,
        color_field=base.color_field if base else "",
    )


def _path_channels(layer: Layer) -> dict[str, object]:
    """The layer's channels. A line through contours follows each contour by itself."""
    channels = dict(layer.channels)
    if not isinstance(layer.mark, (Line, Area)):
        return channels
    if layer.transforms and isinstance(layer.transforms[-1], ContourTransform):
        return {"detail": Field("path"), "order": Field("order")} | channels
    return channels


def _reject_undrawn_rows(
    fig: Figure, table: Table, layers: tuple[ResolvedLayer, ...], levels: tuple[str, ...],
) -> None:
    """A row whose group is blank, or is not one of the figure's groups while its
    layer's other rows are, is never drawn. ``blank="skip"`` allows the first."""
    scale = fig.scales.get("color")
    skip = isinstance(scale, CategoricalScale) and scale.blank == "skip"
    for layer in layers:
        rows = layer.rows(table)
        if layer.color_field is None:
            continue
        values = [str(value) for value in rows.column(layer.color_field).values]
        known = set(levels)
        overlaps = any(value in known for value in values)
        if levels and not overlaps and not layer.color and not layer.fill and (own := sorted(set(values) - {""})):
            raise ValueError(
                f"color column {layer.color_field!r} has the groups {own}, which the legend would not name; it has "
                f"{list(levels)}. List every group, as in ff.categorical(levels=[...]), or draw this layer in one "
                f"color, as in ff.{layer.mark_kind}({'fill' if layer.mark_kind in ('point', 'bar', 'area') else 'ink'}=\"#64748b\")")
        for key, value in zip(rows.keys, values, strict=True):
            if value == "" and not skip:
                raise ValueError(
                    f"color column {layer.color_field!r} has a blank group at row {str(key)!r}, "
                    "which would not be drawn. Fix the value or remove the row. If another "
                    'layer draws it, declare ff.categorical(..., blank="skip")'
                )
            if value and overlaps and value not in known:
                raise ValueError(
                    f"color column {layer.color_field!r} has the unlisted group {value!r} at row {str(key)!r}, "
                    f"which would not be drawn. The plot's groups are {list(levels)}. Fix the value, or list "
                    "every group, as in ff.categorical(levels=[...])"
                )


def _org_color_map(
    fig: Figure, levels: tuple[str, ...], theme: ResolvedTheme
) -> dict[str, RGB]:
    """Org/point categorical colour binding. Honours an EXPLICIT hex ``range`` on
    the color CategoricalScale, one colour per level, so a figure can pin series
    colours to a reference scheme; otherwise the theme palette."""
    scale = fig.scales.get("color")
    if isinstance(scale, CategoricalScale) and scale.range_:
        rng = scale.range_
        if len(rng) < len(levels):
            raise ValueError(
                f"color scale has {len(rng)} colors for {len(levels)} groups, so some groups "
                f"would look the same; list one color per group: {list(levels)}"
            )
        return {org: hex_rgb(rng[i]) for i, org in enumerate(levels)}
    return theme.color_for(levels)


def _color_levels(fig: Figure, table: Table, color_field: str) -> tuple[str, ...]:
    """The color groups in order: the scale's levels, else the sorted values. A blank
    value belongs to no group, so that layer does not draw the row."""
    scale = fig.scales.get("color")
    if isinstance(scale, CategoricalScale) and scale.levels:
        levels = tuple(scale.levels)
        if "" in levels:
            raise ValueError(
                "categorical color scale levels must not include the empty-string "
                "undrawn sentinel"
            )
        unknown = {str(v) for v in table.column(color_field).values} - set(levels)
        unknown.discard("")
        if unknown:
            raise ValueError(
                f"color rows have values absent from color scale levels: {sorted(unknown)}"
            )
        return levels
    column = table.column(color_field)
    return column.in_order({str(value) for value in column.values} - {""})


def _source_name(column: str, transform: object) -> str:
    """What a transform's output column shows, in the names of the data it came from."""
    names: dict[str, str] = {}
    if isinstance(transform, Bin):
        names = {"bin_start": transform.field, "bin_end": transform.field, "zero": "count"}
    elif isinstance(transform, Summary):
        names = dict.fromkeys(("center", "low", "high"), transform.value)
    elif isinstance(transform, Survival):
        names = {"time": transform.time, "low": "survival", "high": "survival"}
    elif isinstance(transform, DoseResponse):
        names = {"dose": transform.dose, "response": transform.response} | dict.fromkeys(
            ("ec50", "low", "high"), transform.dose)
    elif isinstance(transform, Density) and transform.output == "density":
        names = {"x": transform.field}
    elif isinstance(transform, Density):
        names = {"value": transform.field, "pos_lo": transform.by, "pos_hi": transform.by}
    elif isinstance(transform, BoxStats):
        names = dict.fromkeys(("level", "center", "x_lo", "x_hi"), transform.by) | dict.fromkeys(
            ("q1", "median", "q3", "lo", "hi", "value"), transform.value)
    elif isinstance(transform, Sina):
        names = {"level": transform.by, "place": transform.by, "value": transform.value}
    elif isinstance(transform, (Regress, Smooth)):
        names = {"x": transform.x} | dict.fromkeys(("fit", "ci_lo", "ci_hi", "value", "smooth"), transform.y)
    return names.get(column, column)


def _field_title(layers: Sequence[Layer], channel: str) -> str:
    # Estimates name an axis better than the ends of their intervals.
    layers = sorted(layers, key=lambda layer: not isinstance(layer.mark, (Point, Bar, Line)))
    for layer in layers:
        field = layer.channels.get(channel)
        if isinstance(field, Field):
            return _source_name(field.name, layer.transforms[-1]) if layer.transforms else field.name
    return channel


def _axis_titles(fig: Figure, layers: Sequence[Layer], percent: str) -> tuple[str, str]:
    """The last title set for each axis, else its column's name. An empty title removes it.
    ``percent`` is an axis that shows shares of its column."""
    titles = {channel: _field_title(layers, channel) for channel in ("x", "y")}
    if percent:
        titles[percent] += " (%)"
    titles |= {g.channel: g.title for g in fig.guides if g.kind == "axis" and g.title is not None}
    return titles["x"], titles["y"]


def _field_name(enc: object) -> str:
    if isinstance(enc, Field):
        return enc.name
    if isinstance(enc, Value):
        raise TypeError(
            f"a channel names a data column, but this one is the constant {enc.v!r}. For one "
            "color on every row, set it on the mark, for example ff.point(fill='#d62728')"
        )
    raise TypeError(f"expected a Field channel, got {enc!r}")


def _declared_frame(fig: Figure, page_w: float, page_h: float) -> Rect:
    """The panel the author set with ``frame()``."""
    ls = fig.layout
    in_l, in_r, in_t, in_b = ls.left, ls.right, ls.top, ls.bottom
    width, height = page_w - in_l - in_r, page_h - in_t - in_b
    if width <= 0.0 or height <= 0.0:
        raise ValueError(
            f"frame(left={in_l:g}, right={in_r:g}, top={in_t:g}, bottom={in_b:g}) leaves no "
            f"room for the plot in a {page_w:g} x {page_h:g} pt figure; the four values are "
            "margins in points"
        )
    return Rect(in_l, in_t, width, height)


def _declared_frame_answer(
    request: PanelRequest, frame: Rect, margin: float, page_w: float, page_h: float,
) -> Rect:
    """Answer a page row that asks for a plot at an exact place, when the author has set
    the frame. The frame does not move: it either matches on the axes asked for, and then
    takes the row's numbers so that all plots agree to the last digit, or it does not.
    """
    usable = Rect(margin, margin, page_w - 2.0 * margin, page_h - 2.0 * margin)
    (x, w), (y, h) = request.target.x or (frame.x, frame.w), request.target.y or (frame.y, frame.h)
    honored = all(abs(asked - own) <= _TARGET_EPS_PT
                  for asked, own in zip((x, y, w, h), (frame.x, frame.y, frame.w, frame.h)))
    panel = Rect(x, y, w, h) if honored else frame
    request.report = PanelReport(panel, honored, _available_insets(usable, frame), usable)
    return panel
