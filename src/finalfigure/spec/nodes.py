"""The typed parts of a saved figure: scales, layouts, marks, transforms, figures, pages.

Each class declares its settings as properties. Those drive the author's checks, the
saved JSON and the checks on loading it. ``check`` holds the rules that involve more
than one setting.
"""

import posixpath
from collections.abc import Iterable, Mapping, Sequence
from pathlib import PureWindowsPath
from typing import Any, Literal

from finalfigure.fonts import _INTER_PS_NAMES, check_family
from finalfigure.spec.channels import Channel, Field
from finalfigure.spec.datasource import DataSource, InlineData, RefData
from finalfigure.spec.properties import (
    UNSET, Bool, Dict, Enum, Float, HasProps, Instance, Int, Label, List, Nullable,
    Property, Settings, Str,
)
from finalfigure.spec.style import CHECKS, STYLE
from finalfigure.spec.validate import JsonPath, SpecValueError, check_names, format_path

VERSION = 2

PT_PER_UNIT = {"in": 72.0, "pt": 1.0, "mm": 72.0 / 25.4, "cm": 72.0 / 2.54}
ANNOTATION_ID_PATTERN = r"^[A-Za-z][A-Za-z0-9._-]*$"
XML_TEXT = r"[\t\n\r\x20-\uD7FF\uE000-\uFFFD\U00010000-\U0010FFFF]*"


def _name(what: str = "a non-empty name", **options: Any) -> Str:
    return Str(".+", what, **options)


def _portable_path() -> Str:
    return Str(r"(?!/)(?![A-Za-z]:)(?!.*\\)(?!(.*/)?\.\.(/|$)).+",
               "a portable relative path without '..' or backslashes")


def _annotation_id() -> Property:
    return Nullable(Str(ANNOTATION_ID_PATTERN, f"an id matching {ANNOTATION_ID_PATTERN!r}"))


class _Record(HasProps):
    """A node compared by value."""

    def __eq__(self, other: object) -> bool:
        return type(other) is type(self) and self.changed() == other.changed()

    def __hash__(self) -> int:
        return hash(tuple(self.changed().items()))

    def __repr__(self) -> str:
        settings = ", ".join(f"{name}={getattr(self, name)!r}" for name in self.__properties__)
        return f"{type(self).__name__}({settings})"


class PhysicalSize(_Record):
    w = Float(gt=0)
    h = Float(gt=0)
    unit = Enum(*sorted(PT_PER_UNIT), default="in", required=True)

    def __init__(self, w: float, h: float, unit: str = "in") -> None:
        super().__init__(w=w, h=h, unit=unit)

    def width_pt(self) -> float:
        return self.w * PT_PER_UNIT[self.unit]

    def height_pt(self) -> float:
        return self.h * PT_PER_UNIT[self.unit]


class FontFace(_Record):
    """One portable static font resource declared on a Figure."""

    family = Str()
    weight = Int(ge=1, le=1000)
    path = _portable_path()
    sha256 = Str("[0-9A-Fa-f]{64}", "64 hexadecimal characters")


def check_font_faces(faces: Sequence[FontFace]) -> None:
    """One family, with distinct weights and files, that includes a regular face."""
    for index, face in enumerate(faces):
        path = ("fonts", index)
        first = faces[0]
        try:
            check_family(face.family)
        except ValueError as error:
            raise SpecValueError(str(error), (*path, "family")) from None
        if face.family != first.family:
            raise SpecValueError(
                f"custom font faces must share one family, got {first.family!r} and {face.family!r}",
                (*path, "family"))
        for other in faces[:index]:
            if face.weight == other.weight:
                raise SpecValueError("custom font face weights must be unique", (*path, "weight"))
            if face.sha256.lower() == other.sha256.lower():
                raise SpecValueError("custom font faces must have unique raw sha256 values", (*path, "sha256"))
    if all(face.weight != 400 for face in faces):
        raise SpecValueError("custom font faces must include a regular weight 400", ("fonts",))


# --- scale specs -----------------------------------------------------------


def _domain() -> List:
    return List(Float(), length=2)


class ScaleSpec(HasProps):
    """Base scale. Subclasses declare the scale family."""

    def check(self) -> None:
        labels = getattr(self, "tick_labels", None)
        ticks = getattr(self, "ticks", None)
        if labels is not None and ticks is None:
            raise SpecValueError("needs ticks too, one for each label", ("tick_labels",))
        count = len(ticks or ())
        if labels is not None and len(labels) != count:
            raise SpecValueError(
                f"expected {count} items to match 'ticks'; got {len(labels)}", ("tick_labels",))
        for name in ("ticks", "levels"):
            values = getattr(self, name, None) or ()
            repeated = [value for i, value in enumerate(values) if value in values[:i]]
            if repeated:
                raise SpecValueError(f"{name} must not repeat {repeated[0]!r}", (name,))
        check_names(getattr(self, "levels", None) or (), "the levels have")


class LinearScale(ScaleSpec, tag="linear"):
    nice_count = Nullable(Float(le=1000))
    domain = Nullable(_domain())
    ticks = Nullable(List(Float()))
    tick_labels = Nullable(List(Label()))
    named = Bool(default=False)  # text data goes to the tick it names, as on a box plot

    def nice(self, count: float = 5) -> "LinearScale":
        return self.clone(nice_count=count)


class CategoricalScale(ScaleSpec, tag="categorical"):
    field = Nullable(Str())
    levels = Nullable(List(Str()))
    range_ = Nullable(List(Str()))  # one colour per level
    blank = Nullable(Enum("skip"))


class TemporalScale(ScaleSpec, tag="temporal"):
    domain = Nullable(List(Label(), length=2))
    ticks = Nullable(List(Label()))
    tick_labels = Nullable(List(Label()))


class LogScale(ScaleSpec, tag="log"):
    domain = Nullable(_domain())
    ticks = Nullable(List(Float()))
    tick_labels = Nullable(List(Label()))
    minor_ticks = Nullable(List(Float()))


class BandScale(ScaleSpec, tag="band"):
    """Equal bands for named levels. On y the first level is the top row."""

    levels = List(Label(), min_items=1)


class SequentialScale(ScaleSpec, tag="sequential"):
    """A continuous colour scale between hex stops, low to high."""

    domain = _domain()
    range_ = List(Str(), min_items=2)
    ticks = List(Float())
    tick_labels = List(Label())


def linear(*, domain: Sequence[float] | None = None,
           ticks: Sequence[float] | None = None,
           tick_labels: Sequence[str] | None = None) -> LinearScale:
    """A linear scale. Without ``domain`` it covers the data and ends on round numbers,
    and without ``ticks`` it picks them. ``tick_labels`` is the text for each tick."""
    return LinearScale(domain=domain, ticks=ticks, tick_labels=tick_labels)


def categorical(field: str | None = None, *,
                levels: Sequence[str] | None = None,
                range: Sequence[str] | None = None,
                blank: str | None = None) -> CategoricalScale:
    """A color per group. ``levels`` sets the order of the groups, and ``range`` one hex
    color for each; without it they come from the theme.

    A row whose group is blank raises an error. ``blank="skip"`` instead leaves the
    row out of that layer, for layers that each draw part of one table."""
    return CategoricalScale(field=field, levels=levels, range_=range, blank=blank)


def temporal(*, domain: Sequence[str] | None = None, ticks: Sequence[str] | None = None,
             tick_labels: Sequence[str] | None = None) -> TemporalScale:
    """A date axis. ``domain`` holds the first and last date and ``ticks`` the dates to mark,
    all as ISO text such as ``"2026-03-01"`` or ``"2026-03-01T06:00"``. Without them the axis
    covers the data and marks round dates. ``tick_labels`` is the text for each tick."""
    return TemporalScale(domain=domain, ticks=ticks, tick_labels=tick_labels)


def log(*, domain: Sequence[float] | None = None, ticks: Sequence[float] | None = None,
        tick_labels: Sequence[str] | None = None,
        minor_ticks: Sequence[float] | None = None) -> LogScale:
    """A logarithmic axis. ``domain`` holds two positive limits, ``ticks`` the values to
    label with ``tick_labels``, and ``minor_ticks`` values that get a mark but no label.
    Without them the axis covers the data and marks round numbers."""
    return LogScale(domain=domain, ticks=ticks, tick_labels=tick_labels, minor_ticks=minor_ticks or None)


def band(levels: Sequence[str]) -> BandScale:
    """Equal bands for named groups, in the order of ``levels``. On y the first is at the top."""
    return BandScale(levels=levels)


def sequential(*, domain: Sequence[float], range: Sequence[str],
               ticks: Sequence[float], tick_labels: Sequence[str]) -> SequentialScale:
    """A continuous color scale over ``domain``, a low and a high value. ``range`` holds two or
    more hex colors from low to high, and ``ticks`` the values that ``tick_labels`` name on
    the color bar."""
    return SequentialScale(domain=domain, range_=range, ticks=ticks, tick_labels=tick_labels)


# --- layout specs ----------------------------------------------------------


class LayoutSpec(HasProps):
    """Where a figure's panels sit on its page. Without one the panel fits the content."""


class DeclaredPanel(LayoutSpec, tag="declared_panel"):
    """A panel at fixed distances in points from the page edges."""

    left = Float()
    right = Float()
    top = Float()
    bottom = Float()


def declared_panel(left: float, right: float, top: float, bottom: float) -> DeclaredPanel:
    return DeclaredPanel(left=left, right=right, top=top, bottom=bottom)


class ImagePanel(LayoutSpec, tag="image"):
    """A picture file in place of a plot, with room in points around it."""

    path = _portable_path()
    sha256 = Str("[0-9A-Fa-f]{64}", "64 hexadecimal characters")
    margins_pt = List(Float(ge=0), length=4, default=[0.0] * 4)  # left, right, top, bottom
    label = Label(default="")
    pixel_size = Nullable(Float(gt=0))  # how much of ``unit`` one pixel shows
    scale_bar = Nullable(Float(gt=0))
    unit = Label(default="µm")
    ink = Str(default="#ffffff")

    def check(self) -> None:
        if self.scale_bar is not None and self.pixel_size is None:
            raise SpecValueError("a scale bar needs pixel_size, the width of one pixel", ("pixel_size",))


class FacetGrid(LayoutSpec, tag="facet_grid"):
    """A grid of panels, one per value of a column, that share their scales."""

    facet_field = Str()
    cols = Int(ge=1, default=2, required=True)
    facet_order = List(Label(), default=[])
    frame = Nullable(Bool())  # None follows the theme; False draws plain names and no box
    strip_fill = Str(default="")
    panel_fill = Str(default="")


def facet_grid(
    facet_field: str,
    *,
    cols: int = 2,
    order: Sequence[str] | None = None,
    frame: bool | None = None,
    strip_fill: str = "",
    panel_fill: str = "",
) -> FacetGrid:
    return FacetGrid(
        facet_field=facet_field, cols=cols, facet_order=() if order is None else order,
        frame=frame, strip_fill=strip_fill, panel_fill=panel_fill,
    )


# --- marks -----------------------------------------------------------------
#
# An empty colour, a zero size and a missing opacity all mean "use the theme's".


class Mark(HasProps):
    """Base mark."""

    @classmethod
    def from_wire(cls, value: Any, path: JsonPath = ()) -> "Mark":
        if isinstance(value, dict) and value.get("kind") == "bar":
            value = {"corner_radius": 0.0, **value}  # earlier versions left out a square corner
        return super().from_wire(value, path)


class _Spread(Property):
    def validate(self, value: Any) -> bool | str:
        if isinstance(value, bool) or isinstance(value, str) and value in ("x", "y"):
            return value
        raise SpecValueError(f"expected true, false, 'x' or 'y', got {value!r}")


class Point(Mark, tag="point"):
    r = Float(default=3.5, required=True)
    fill = Str(default="")  # used when no color channel is mapped
    series_r = Dict(Float(), default={})  # radius for some series; the rest use ``r``
    shape = Str(default="")  # a Vega symbol path in a unit box; empty is a circle
    stroke_color = Str(default="")
    stroke_width = Nullable(Float())  # None follows the theme; 0 draws no outline
    hollow = Bool(default=False)
    opacity = Nullable(Float())
    spread = _Spread(default=False)


class Text(Mark, tag="text"):
    id = _annotation_id()  # set to make a fixed label movable in the browser editor
    content = Label(default="")
    format = Str(default="")
    dx = Float(default=0.0)
    dy = Float(default=0.0)
    align = Str(default="center")
    baseline = Str(default="middle")
    fill = Str(default="")
    size = Float(default=0.0)
    weight = Int(default=400)
    angle = Float(default=0.0)  # degrees clockwise, so 330 rises to the right


DEFAULT_BAR_RADIUS_PT = 2.0


class Bar(Mark, tag="bar"):
    baseline = Float(default=0.0, required=True)
    fill = Str(default="")
    size = Float(default=0.0)  # bar thickness; zero is 80% of an automatic band
    corner_radius = Float(default=DEFAULT_BAR_RADIUS_PT, required=True)
    fill_opacity = Nullable(Float())
    stroke_opacity = Nullable(Float())
    stack = Enum("", "total", "percent", default="")


class Line(Mark, tag="line"):
    width = Float(default=1.5, required=True)
    series_width = Dict(Float(), default={})  # width for some series; the rest use ``width``
    ink = Str(default="")
    dash = List(Float(), default=[])  # on and off lengths in points
    opacity = Nullable(Float())
    step = Bool(default=False)  # hold each value until the next x


class Area(Mark, tag="area"):
    baseline = Float(default=0.0, required=True)
    fill = Str(default="", required=True)  # empty is the group's color, or blue without groups
    fill_opacity = Nullable(Float())
    step = Bool(default=False)


class Rule(Mark, tag="rule"):
    width = Float(default=1.0, required=True)
    dash = List(Float(), default=[])
    color = Str(default="")
    opacity = Nullable(Float())


class SigBracket(Mark, tag="sig_bracket"):
    """A span between two positions, a hook at each end and a label in the middle."""

    hook = Float()
    hook_unit = Enum("data", "pt", default="data")
    offset_pt = Float(default=0.0)
    width = Float(default=1.0)
    ink = Str(default="")
    text = Label(default="")
    text_size = Float(default=0.0)
    text_dx = Float(default=0.0)
    text_dy = Float(default=0.0)
    text_fill = Str(default="")
    text_weight = Int(default=400)


class Segment(Mark, tag="segment"):
    width = Float(default=1.25, required=True)
    ink = Str(default="")
    dash = List(Float(), default=[])
    opacity = Nullable(Float())
    cap = Float(ge=0, default=0.0)  # the length in points of a bar across each end


class Arc(Mark, tag="arc"):
    radius = Float()
    stroke_color = Str(default="")
    stroke_width = Float(default=0.0)
    fill_opacity = Nullable(Float())


class RectXY(Mark, tag="rect_xy"):
    fill = Str(default="")
    stroke_width = Float(default=0.0)
    corner_radius = Float(default=0.0)
    round_end = Enum("", "x2", "y2", default="")
    fill_opacity = Nullable(Float())
    stroke_opacity = Nullable(Float())


def point(*, r: float | None = None, fill: str = "",
          series_r: Mapping[str, float] | None = None,
          shape: str = "", stroke_color: str = "", stroke_width: float | None = None,
          hollow: bool = False, opacity: float | None = None, spread: bool | Literal["x", "y"] = False) -> Point:
    """A point. Its radius ``r`` is 3.5 points, or that of a style profile.
    ``shape`` is a Vega symbol path in a unit box, and empty is a circle.
    ``stroke_color`` and ``stroke_width`` outline it, by default as the theme does, and
    ``stroke_width=0`` draws no outline. ``hollow`` draws only the outline.
    ``spread="x"`` separates overlapping dots horizontally, keeping y exact. Use ``spread="y"``
    to keep x exact. With one categorical axis, ``spread=True`` moves dots along that axis."""
    return Point(r=UNSET if r is None else r, fill=fill, series_r=series_r or {}, shape=shape, stroke_color=stroke_color,
                 stroke_width=stroke_width, hollow=hollow, opacity=opacity, spread=spread)


def line(*, width: float | None = None,
         series_width: Mapping[str, float] | None = None,
         ink: str = "", dash: Sequence[float] = (),
         opacity: float | None = None, step: bool = False) -> Line:
    """A line through the rows of each ``color`` group in x order. A ``detail`` channel splits a
    group into separate lines, and an ``order`` channel replaces x as the order. Its ``width``
    is 1.5 points, or that of a style profile. ``step=True`` holds each value until the next
    row, as in a survival curve."""
    return Line(width=UNSET if width is None else width, series_width=series_width or {}, ink=ink, dash=dash, opacity=opacity, step=step)


def area(*, baseline: float = 0.0, fill: str = "",
         fill_opacity: float | None = None, step: bool = False) -> Area:
    """A filled region, one for each ``color`` group. Without ``fill`` it has the color of its
    group, and without ``fill_opacity`` it uses the theme's. ``step=True`` holds each value
    until the next row."""
    return Area(baseline=baseline, fill=fill, fill_opacity=fill_opacity, step=step)


def rule(*, width: float = 1.0, dash: Sequence[float] = (),
         color: str = "", opacity: float | None = None) -> Rule:
    """A constant reference line: solid, opaque and in the theme's ink by default."""
    return Rule(width=width, dash=dash, color=color, opacity=opacity)


def text(*, content: str = "", dx: float = 0.0, dy: float = 0.0,
         align: str = "center", baseline: str = "middle", fill: str = "",
         size: float = 0.0, angle: float = 0.0, weight: int = 400,
         id: str | None = None, format: str = "") -> Text:
    """Place constant ``content`` at ``x=ff.val(...), y=ff.val(...)``. To print a column
    beside a plot, map ``y`` and ``text``, omit ``x`` and optionally set ``format=".2f"``.
    Facets also accept an ``x`` position for each row.
    An explicit ``id`` enables saved translation of unrotated constant labels
    in declared Cartesian frames."""
    if align not in ("left", "center", "right"):
        raise SpecValueError(f"text align takes 'left', 'center' or 'right', got {align!r}")
    if baseline != "middle":  # older saved figures can hold another value, which is ignored
        raise SpecValueError(f"text baseline {baseline!r} has no effect: text always sits on its y value. "
                             "Leave baseline out and move the text with dy")
    return Text(id=id, content=content, format=format, dx=dx, dy=dy, align=align,
                baseline=baseline, fill=fill, size=size, weight=weight, angle=angle)


def bar(*, baseline: float = 0.0, fill: str = "", size: float = 0.0, corner_radius: float = DEFAULT_BAR_RADIUS_PT,
        fill_opacity: float | None = None, stroke_opacity: float | None = None,
        stack: bool | str = False) -> Bar:
    """A bar with a square baseline and rounded value end. Use ``corner_radius=0`` for square corners.

    The radius in points is limited to half the shorter side. A zero ``size``
    uses 80% of the category band on automatic categorical axes.

    With a ``color`` column that splits each category, the bars stand side by side.
    ``stack=True`` puts them on top of each other, and ``stack="percent"`` also makes each
    stack add up to 100.
    """
    if stack not in (False, True, "", "total", "percent"):
        raise SpecValueError(f"bar stack takes True, False or 'percent', got {stack!r}")
    return Bar(baseline=baseline, fill=fill, size=size, corner_radius=corner_radius,
               fill_opacity=fill_opacity, stroke_opacity=stroke_opacity,
               stack={True: "total", False: ""}.get(stack, stack))


def sig_bracket(*, hook: float, hook_unit: str = "data", offset_pt: float = 0.0,
                width: float = 1.0, ink: str = "",
                text: str = "", text_size: float = 0.0, text_dx: float = 0.0,
                text_dy: float = 0.0, text_fill: str = "",
                text_weight: int = 400) -> SigBracket:
    """A significance bracket. For a vertical one give ``x=ff.val(position)`` and its ends
    as ``y`` and ``y2``; for a horizontal one ``y``, ``x`` and ``x2``. An end is a number or
    the name of a band. ``offset_pt`` shifts the bracket right (vertical) or up (horizontal)
    in points. ``hook`` uses data units by default. Set ``hook_unit="pt"`` for fixed lengths
    pointing left or down. ``text_dx`` and ``text_dy`` move the midpoint label in points."""
    return SigBracket(hook=hook, hook_unit=hook_unit, offset_pt=offset_pt,
                      width=width, ink=ink, text=text, text_size=text_size,
                      text_dx=text_dx, text_dy=text_dy, text_fill=text_fill, text_weight=text_weight)


def arc(*, radius: float, stroke_color: str = "", stroke_width: float = 0.0,
        fill_opacity: float | None = None) -> Arc:
    """A sector of a circle of ``radius`` points, centred at ``x``/``y``, from angle
    ``theta`` to ``theta2`` in radians (0 at 12 o'clock, clockwise)."""
    return Arc(radius=radius, stroke_color=stroke_color, stroke_width=stroke_width, fill_opacity=fill_opacity)


def segment(*, width: float = 1.25, ink: str = "",
            dash: Sequence[float] = (),
            opacity: float | None = None, cap: float = 0.0) -> Segment:
    """One straight line per row, for example a confidence interval beside a ``point``.
    Vertical: map ``x``, ``y`` and ``y2``. Horizontal: map ``y``, ``x`` and ``x2``.
    ``ink`` is its colour when no color channel is mapped; ``dash`` lists on and off
    lengths in points. ``cap`` draws a bar of that length across each end."""
    return Segment(width=width, ink=ink, dash=dash, opacity=opacity, cap=cap)


def rect_xy(*, fill: str = "", stroke_width: float = 0.0,
            corner_radius: float = 0.0, round_end: str = "", fill_opacity: float | None = None,
            stroke_opacity: float | None = None) -> RectXY:
    """One rectangle per row: map all four of ``x``/``x2`` and ``y``/``y2``. ``fill`` is
    its colour when no color channel is mapped; ``stroke_width`` > 0 outlines it. A
    positive ``corner_radius`` rounds all four corners unless ``round_end="x2"`` or
    ``"y2"`` selects just the two at that endpoint."""
    return RectXY(fill=fill, stroke_width=stroke_width, corner_radius=corner_radius, round_end=round_end,
                  fill_opacity=fill_opacity, stroke_opacity=stroke_opacity)


# --- transforms ------------------------------------------------------------


class TransformSpec(HasProps):
    """A table derived from a layer's data before it is drawn."""

    def _only_for(self, setting: str, choice: str, *names: str) -> None:
        """Reject a changed option that ``setting``'s current choice would ignore."""
        if getattr(self, setting) == choice:
            return
        for name in names:
            if name in self.changed():
                raise SpecValueError(
                    f"{type(self).__name__} {name} is only used when {setting} is {choice!r}", (name,))

    def _distinct(self, *names: str) -> None:
        columns = [getattr(self, name) for name in names]
        if len(set(columns)) != len(columns):
            raise SpecValueError(
                f"{type(self).__name__} {', '.join(names)} must be distinct columns, got {columns}")

    def _keeps(self, name: str | None, *outputs: str) -> None:
        """Reject a group column that an output column would replace."""
        if name in outputs:
            raise SpecValueError(f"{type(self).__name__} writes a column named {name!r}; rename yours", ("by",))


AGGREGATE_OPS = ("mean", "median", "sum", "count", "min", "max")


class Bin(TransformSpec, tag="bin"):
    """Histogram bins from ``width`` and optional ``start``, or ``count``, or neither.
    Output columns: ``bin_start``, ``bin_end``, ``count``, ``zero``."""

    field = _name()
    count = Int(ge=0, default=0)
    width = Float(ge=0, default=0.0)
    start = Nullable(Float())

    def check(self) -> None:
        if self.count and self.width:
            raise SpecValueError("Bin width cannot be combined with count", ("width",))
        if self.start is not None and not self.width:
            raise SpecValueError("Bin start requires width", ("start",))


class Aggregate(TransformSpec, tag="aggregate"):
    """One row per ``by`` group, with a column named ``<op>_<field>`` for each pair."""

    by = _name()
    fields = List(Str())
    ops = List(Enum(*AGGREGATE_OPS))

    def check(self) -> None:
        if len(self.fields) != len(self.ops):
            raise SpecValueError(
                f"Aggregate needs one op per field; got {len(self.fields)} fields and {len(self.ops)} ops",
                ("ops",))


class Summary(TransformSpec, tag="summary"):
    """The center of each group and the ends of its error bar. Output columns: the ``by``
    columns, ``center``, ``low``, ``high``, ``n`` and ``row``."""

    value = _name()
    by = List(_name(), min_items=1)
    center = Enum("mean", "median", "geomean", default="mean")
    error = Enum("sem", "sd", "ci", "iqr", "range", "none", default="sem")
    ci = Float(gt=0, lt=1, default=0.95)

    def check(self) -> None:
        if len({self.value, *self.by}) != len(self.by) + 1:
            raise SpecValueError(f"Summary needs different columns, got {[self.value, *self.by]}")
        for name in self.by:
            self._keeps(name, "center", "low", "high", "n", "row")
        if self.center == "median" and self.error in ("sem", "sd", "ci"):
            raise SpecValueError(f"a median has no {self.error!r} error bar; use 'iqr', 'range' or 'none'", ("error",))
        self._only_for("error", "ci", "ci")


class Smooth(TransformSpec, tag="smooth"):
    """A rolling mean, or a degree-1 LOESS with tricube weights."""

    method = Enum("rolling", "loess")
    x = _name()
    y = _name()
    window = Int(ge=1, default=5)
    span = Float(gt=0, le=1, default=0.75)
    key = Nullable(_name())

    def check(self) -> None:
        self._only_for("method", "loess", "span")
        self._only_for("method", "rolling", "window", "key")


_MAX_SAMPLES = 10_000  # points along one curve; more only makes a file that is slow to open


class Density(TransformSpec, tag="density"):
    """A Gaussian kernel density, or the two edges of one normalized violin."""

    field = _name()
    bandwidth = Float(ge=0, default=0.0)  # zero is Silverman's rule
    grid = Nullable(List(Float(), length=3))  # min, max, count
    output = Enum("density", "violin_edges", default="density")
    by = Nullable(_name())
    level = Nullable(_name())
    center = Float(default=0.0)
    halfwidth = Float(gt=0, default=0.4)

    def check(self) -> None:
        if self.grid is not None:
            lo, hi, count = self.grid
            if lo >= hi or not count.is_integer() or not 2 <= count <= _MAX_SAMPLES:
                raise SpecValueError(
                    f"Density grid needs min < max and a whole count from 2 to {_MAX_SAMPLES}, got {self.grid}", ("grid",))
        self._only_for("output", "violin_edges", "by", "level", "center", "halfwidth")
        if self.output == "violin_edges" and (self.by is None or self.level is None):
            raise SpecValueError("Density output='violin_edges' requires both by and level")


class BoxStats(TransformSpec, tag="box_stats"):
    """Type-7 quartiles with Tukey whiskers, or the outlier rows, for each level."""

    value = _name()
    by = _name()
    levels = List(Label(".+", "a non-empty level"), min_items=1)
    output = Enum("stats", "outliers", default="stats")
    box_halfwidth = Float(gt=0, default=0.3)
    whisker = Float(gt=0, default=1.5)
    key = Nullable(_name())

    def check(self) -> None:
        self._distinct("value", "by")
        if len(set(self.levels)) != len(self.levels):
            raise SpecValueError(f"BoxStats levels must be unique, got {self.levels}", ("levels",))
        check_names(self.levels, "the levels have")
        self._only_for("output", "outliers", "key")
        self._only_for("output", "stats", "box_halfwidth")


class Sina(TransformSpec, tag="sina"):
    """Every value, moved sideways within the density of its level. Output columns: ``level``,
    ``place``, ``value``, ``source_key`` and ``row``, its position in the data."""

    value = _name()
    by = _name()
    levels = List(Label(".+", "a non-empty level"), min_items=1)
    halfwidth = Float(gt=0, default=0.38)
    bandwidth = Float(ge=0, default=0.0)  # zero is Silverman's rule
    key = Nullable(_name())

    def check(self) -> None:
        self._distinct("value", "by")
        if len(set(self.levels)) != len(self.levels):
            raise SpecValueError(f"Sina levels must be unique, got {self.levels}", ("levels",))
        check_names(self.levels, "the levels have")


class Regress(TransformSpec, tag="regress"):
    """A least-squares line's endpoints, or the confidence band of its mean on a grid."""

    x = _name()
    y = _name()
    output = Enum("line", "band", default="line")
    ci = Float(gt=0, lt=1, default=0.95)
    grid_count = Int(ge=2, le=_MAX_SAMPLES, default=100)

    def check(self) -> None:
        self._distinct("x", "y")
        self._only_for("output", "band", "grid_count")


class Survival(TransformSpec, tag="survival"):
    """The Kaplan-Meier estimate at each event, or at each time a follow-up ended without one,
    in percent. Output columns: ``by``, ``time``, ``survival``, ``low``, ``high``, ``at_risk``, ``events``, ``row``."""

    time = _name()
    event = _name()
    by = Nullable(_name())
    output = Enum("curve", "censored", default="curve")
    ci = Float(gt=0, lt=1, default=0.95)

    def check(self) -> None:
        self._distinct("time", "event")
        self._keeps(self.by, "time", "survival", "low", "high", "at_risk", "events", "row")


class DoseResponse(TransformSpec, tag="dose_response"):
    """A four-parameter logistic curve, or its halfway dose. Output columns: ``by`` and ``row``,
    with ``dose`` and ``response``, or with ``ec50``, ``low``, ``high``, ``slope``, ``bottom``
    and ``top``."""

    dose = _name()
    response = _name()
    by = Nullable(_name())
    output = Enum("curve", "ec50", default="curve")
    bottom = Nullable(Float())
    top = Nullable(Float())
    ci = Float(gt=0, lt=1, default=0.95)
    grid_count = Int(ge=2, le=_MAX_SAMPLES, default=100)

    def check(self) -> None:
        self._distinct("dose", "response")
        self._keeps(self.by, "dose", "response", "ec50", "low", "high", "slope", "bottom", "top", "row")
        self._only_for("output", "ec50", "ci")
        self._only_for("output", "curve", "grid_count")
        if self.bottom is not None and self.top is not None and self.bottom >= self.top:
            raise SpecValueError(f"DoseResponse bottom must be below top, got {self.bottom} and {self.top}", ("bottom",))


CONTOUR_RESERVED_COLUMNS = ("level", "level_key", "path", "order", "contour_key")


class ContourTransform(TransformSpec, tag="contour"):
    """Lines of equal ``z`` over a regular ``x``/``y`` grid, by marching squares."""

    x = _name()
    y = _name()
    z = _name()
    levels = List(Float(), min_items=1)

    def check(self) -> None:
        self._distinct("x", "y", "z")
        for name in ("x", "y"):
            if getattr(self, name) in CONTOUR_RESERVED_COLUMNS:
                raise SpecValueError(
                    f"ContourTransform {name} uses a reserved output column name", (name,))
        for low, high in zip(self.levels, self.levels[1:]):
            if high <= low:
                raise SpecValueError(
                    f"ContourTransform levels must be strictly increasing; got {low!r} then {high!r}",
                    ("levels",))
            if format(low, "g") == format(high, "g"):
                raise SpecValueError(
                    f"ContourTransform levels {low!r} and {high!r} both format to {low:g}; "
                    "space or round the levels", ("levels",))


def bin(field: str, *, count: int = 0, width: float = 0.0,
        start: float | None = None) -> Bin:
    """Count values in histogram bins. Give ``width`` and perhaps ``start``, the lower edge of
    the first bin, or ``count``. With neither, the bins have a round width."""
    return Bin(field=field, count=count, width=width, start=start)


def aggregate(by: str, fields: Sequence[str], ops: Sequence[str]) -> Aggregate:
    """One row per ``by`` group, with a column named ``<op>_<field>`` for each pair."""
    return Aggregate(by=by, fields=fields, ops=ops)


def summary(value: str, by: str | Sequence[str], *, center: str = Summary.center.default,
            error: str = Summary.error.default, ci: float = Summary.ci.default) -> Summary:
    """The mean of ``value`` in each group, as ``center``, and the ends of an error bar, as
    ``low`` and ``high``. ``by`` names one or more columns. ``error`` is ``"sem"``, ``"sd"``,
    ``"ci"`` (a t-based confidence interval of the mean, 95% unless ``ci`` says otherwise),
    ``"iqr"``, ``"range"`` or ``"none"``. ``center`` can also be ``"median"`` or, for values
    on a log scale such as titers, ``"geomean"``."""
    return Summary(value=value, by=[by] if isinstance(by, str) else by, center=center, error=error, ci=ci)


def smooth(
    method: str,
    x: str,
    y: str,
    *,
    window: int = Smooth.window.default,
    span: float = Smooth.span.default,
    key: str | None = None,
) -> Smooth:
    """A ``"rolling"`` mean over ``window`` rows, or a ``"loess"`` curve whose local lines each
    use the ``span`` share of the rows."""
    return Smooth(method=method, x=x, y=y, window=window, span=span, key=key)


def density(
    field: str,
    *,
    bandwidth: float = 0.0,
    grid: Sequence[float] | None = None,
    output: str = Density.output.default,
    by: str | None = None,
    level: str | None = None,
    center: float = 0.0,
    halfwidth: float = Density.halfwidth.default,
) -> Density:
    """A Gaussian density curve, or with ``output="violin_edges"`` the sides of one violin."""
    return Density(field=field, bandwidth=bandwidth, grid=grid, output=output, by=by,
                   level=level, center=center, halfwidth=halfwidth)


def box_stats(
    value: str,
    by: str,
    levels: Sequence[str],
    *,
    output: str = BoxStats.output.default,
    box_halfwidth: float = BoxStats.box_halfwidth.default,
    whisker: float = BoxStats.whisker.default,
    key: str | None = None,
) -> BoxStats:
    """Quartiles and whisker ends for each level, or with ``output="outliers"`` the rows
    beyond the whiskers."""
    return BoxStats(value=value, by=by, levels=levels, output=output,
                    box_halfwidth=box_halfwidth, whisker=whisker, key=key)


def sina(value: str, by: str, levels: Sequence[str], *, halfwidth: float = Sina.halfwidth.default,
         bandwidth: float = 0.0, key: str | None = None) -> Sina:
    """Every value of each level, moved sideways from places 0, 1, 2... by up to ``halfwidth``
    where values are dense and less where they are sparse."""
    return Sina(value=value, by=by, levels=levels, halfwidth=halfwidth, bandwidth=bandwidth, key=key)


def regress(
    x: str,
    y: str,
    *,
    output: str = Regress.output.default,
    ci: float = Regress.ci.default,
    grid_count: int = Regress.grid_count.default,
) -> Regress:
    """A least-squares line, or with ``output="band"`` the confidence band of its mean."""
    return Regress(x=x, y=y, output=output, ci=ci, grid_count=grid_count)


def survival(time: str, event: str, by: str | None = None, *,
             output: str = Survival.output.default, ci: float = Survival.ci.default) -> Survival:
    """The Kaplan-Meier estimate, for a line or area with ``step=True``. ``event`` is 1 or True
    where the event happened and 0 or False where follow-up ended without it. ``low`` and
    ``high`` are the pointwise confidence interval, on the log-log scale."""
    return Survival(time=time, event=event, by=by, output=output, ci=ci)


def dose_response(dose: str, response: str, by: str | None = None, *,
                  output: str = DoseResponse.output.default,
                  bottom: float | None = None, top: float | None = None,
                  ci: float = DoseResponse.ci.default,
                  grid_count: int = DoseResponse.grid_count.default) -> DoseResponse:
    """A four-parameter logistic curve, or with ``output="ec50"`` its halfway dose (the IC50 or
    EC50) and confidence interval. ``bottom`` and ``top`` hold an end of the curve at a known
    value, such as 0 and 100 for percentages of a control."""
    return DoseResponse(dose=dose, response=response, by=by, output=output, bottom=bottom, top=top,
                        ci=ci, grid_count=grid_count)


def contour(*, x: str, y: str, z: str,
            levels: Sequence[float]) -> ContourTransform:
    """Lines of equal ``z`` at each of ``levels``, over a regular grid of ``x`` and ``y``."""
    return ContourTransform(x=x, y=y, z=z, levels=levels)


# --- layer -----------------------------------------------------------------


class Layer(HasProps):
    mark = Instance(Mark)
    channels = Dict(Channel())
    key = Nullable(Str())  # the column that identifies a row
    path_id = Nullable(_name())  # names the one path of a transformed Line layer
    transforms = List(Instance(TransformSpec), default=[])  # applied in order

    def check(self) -> None:
        if self.path_id is None:
            return
        if not isinstance(self.mark, Line) or not self.transforms:
            raise SpecValueError("path_id requires a transform-bearing Line layer", ("path_id",))
        split = sorted({"color", "detail", "order"}.intersection(self.channels))
        if split:
            raise SpecValueError(
                "path_id requires one unsplit Line path; remove " + ", ".join(map(repr, split)), ("path_id",))


# --- annotations -----------------------------------------------------------


class Annotation(HasProps):
    """Base annotation."""

    id = _annotation_id()


class DirectLabel(Annotation, tag="direct_label"):
    text = Channel()
    from_layer = Float(default=0.0, required=True)
    overrides = Nullable(Str())


class RiskTable(Annotation, tag="risk_table"):
    """How many of each group are still followed at each x tick, in rows under the axis."""

    time = _name()
    by = Nullable(_name())
    title = Label(default="No. at risk")


def direct_labels(
    *,
    text: str,
    id: str | None = None,
    from_layer: int = 0,
    overrides: str | None = None,
) -> DirectLabel:
    return DirectLabel(id=id, text=text, from_layer=from_layer, overrides=overrides)


# --- guides -------------------------------------------------------


class Guide(HasProps):
    """Settings for one axis, legend or grid. A setting left out keeps the theme's."""

    kind = Enum("axis", "legend", "grid")
    channel = Str()
    title = Nullable(Str())
    ticks = Nullable(Bool())  # False hides an axis's tick marks
    label_angle = Float(default=0.0)
    orient = Str(default="")  # a legend's place; empty follows the theme
    values = Nullable(List(Str()))  # the levels a legend shows
    grid_dash = List(Float(), default=[])
    label_gap = Nullable(Float())  # panel edge to tick labels
    title_gap = Nullable(Float())  # tick labels to axis title
    label_size = Nullable(Float())
    title_size = Nullable(Float())
    label_flush = Nullable(Bool())  # keep an x axis's end labels inside the panel
    multiline_align = Nullable(Enum("center", "first"))
    tick_length = Nullable(Float(gt=0))
    tick_width = Nullable(Float(gt=0))

    def check(self) -> None:
        """Reject an option no renderer would read, rather than ignore it."""
        def declared(*names: str) -> list[str]:
            return [n for n in names if getattr(self, n) is not None]

        if declared("multiline_align") and (self.kind != "axis" or self.channel != "y"):
            raise SpecValueError("multiline_align requires guide(axis='y')")
        for name in declared("tick_length", "tick_width"):
            if self.kind != "axis":
                raise SpecValueError(f"{name} requires guide(axis=...)")
            if self.ticks is False:
                raise SpecValueError(f"{name} has no effect with ticks=False")
        if self.kind == "axis":
            unread = (declared("label_flush") if self.channel == "y"
                      else declared("label_gap", "title_gap", "label_size"))
            if unread:
                raise SpecValueError(
                    f"guide(axis={self.channel!r}) does not support {', '.join(unread)}")
        if self.kind == "legend" and self.orient.endswith("-grid"):
            unread = declared("label_size", "title_size")
            if unread:
                raise SpecValueError(
                    f"guide(legend=..., orient={self.orient!r}) does not support {', '.join(unread)}")


# --- figure ----------------------------------------------------------------


# The columns each transform reads. Its other names are ones it writes.
_INPUT_COLUMNS: dict[type[TransformSpec], tuple[str, ...]] = {
    Bin: ("field",),
    Aggregate: ("by", "fields"),
    Summary: ("value", "by"),
    Smooth: ("x", "y", "key"),
    Density: ("field", "by"),
    BoxStats: ("value", "by", "key"),
    Sina: ("value", "by", "key"),
    Regress: ("x", "y"),
    Survival: ("time", "event", "by"),
    DoseResponse: ("dose", "response", "by"),
    ContourTransform: ("x", "y", "z"),
}


def first_row_layer(layers: "Sequence[Layer]") -> "Layer | None":
    """The first layer that draws the figure's own rows, whose key names them."""
    return next((layer for layer in layers if not layer.transforms
                 and not isinstance(layer.mark, (Rule, Text, SigBracket))), None)


def _columns_in_use(fig: "Figure") -> set[str]:
    names: set[object] = set()
    layers = fig.layers or ()
    first_own = first_row_layer(layers)
    for layer in layers:
        if layer.transforms:
            # A later transform reads the one before it, not the figure's table.
            first = layer.transforms[0]
            for prop in _INPUT_COLUMNS[type(first)]:
                value = getattr(first, prop)
                names.update(value if isinstance(value, list) else [value])
        else:
            read = [c.name for c in (layer.channels or {}).values() if isinstance(c, Field)]
            names.update(read)
            # With only constants, or on an area over other marks, key is a name and not a column.
            if read and (layer is first_own or not isinstance(layer.mark, Area)):
                names.add(layer.key)
    names.update(
        note.text.name for note in fig.annotations or ()
        if isinstance(note, DirectLabel) and isinstance(note.text, Field)
    )
    names.update(name for note in fig.annotations or () if isinstance(note, RiskTable) for name in (note.time, note.by))
    if isinstance(fig.layout, FacetGrid):
        names.add(fig.layout.facet_field)
    return {name for name in names if isinstance(name, str)}


def data_in_use(fig: "Figure") -> InlineData | RefData:
    """The figure's data without the columns nothing in it reads. A table often holds
    names or notes that have no place in a saved figure."""
    data = fig.data
    if not isinstance(data, InlineData):
        return data
    used = _columns_in_use(fig)
    for name, reason in data.unusable.items():
        if name in used:
            raise SpecValueError(reason)
    for name in sorted(used & set(data.columns)):
        if data.dtypes[name] == "str" and None in data.columns[name]:  # it would draw a group "None"
            raise SpecValueError(f"data column {name!r} contains missing values; drop or fill those rows")
    return InlineData(
        columns={name: values for name, values in data.columns.items() if name in used},
        dtypes={name: dtype for name, dtype in data.dtypes.items() if name in used},
        levels={name: levels for name, levels in data.levels.items() if name in used},
    )


class Figure(HasProps):
    version = Enum(VERSION, default=VERSION, required=True)
    id = Str(default="figure", required=True)
    size = Instance(PhysicalSize, default=PhysicalSize(6.5, 4.5, "in"), required=True)
    theme_ref = Str(default="house", required=True)
    style = Settings(STYLE)
    checks = Settings(CHECKS)
    page_overflow = Enum("error", "clip", default="error")  # "clip" allows ink off the page
    data = Instance(DataSource, default=None, required=True)
    fonts = List(Instance(FontFace), default=[])
    layers = List(Instance(Layer), default=[], required=True)
    guides = List(Instance(Guide), default=[], required=True)
    annotations = List(Instance(Annotation), default=[], required=True)
    annotation_overrides = Nullable(_name("a file path"))  # where saved label moves live
    scales = Dict(Instance(ScaleSpec), default={}, required=True)
    layout = Nullable(Instance(LayoutSpec))

    def check(self) -> None:
        if self.fonts:
            check_font_faces(self.fonts)
        ids: set[str] = set()
        named = [(("annotations", i, "id"), note.id) for i, note in enumerate(self.annotations)]
        named += [(("layers", i, "mark", "id"), layer.mark.id)
                  for i, layer in enumerate(self.layers) if isinstance(layer.mark, Text)]
        for path, annotation_id in named:
            if annotation_id is not None and annotation_id in ids:
                raise SpecValueError(f"duplicate annotation id {annotation_id!r}", path)
            ids.add(annotation_id)
        labels = [i for i, note in enumerate(self.annotations) if isinstance(note, DirectLabel)]
        if len(labels) > 1:
            raise SpecValueError(
                "at most one DirectLabel annotation is supported", ("annotations", labels[1]))
        if labels and self.annotation_overrides is not None and self.annotations[labels[0]].overrides:
            raise SpecValueError(
                "cannot be combined with annotation_overrides", ("annotations", labels[0], "overrides"))

    def to_wire(self) -> dict[str, Any]:
        return HasProps.to_wire(self.clone(data=data_in_use(self)))

    @classmethod
    def from_wire(cls, value: Any, path: JsonPath = ()) -> "Figure":
        if isinstance(value, dict) and "kind" in value:
            raise SpecValueError(f"expected a figure, got a nested {value['kind']!r} document", path)
        if isinstance(value, dict):
            # Earlier versions saved the first two, which drawing never read, and the frame
            # as four insets.
            insets = value.get("panel_insets")
            value = {name: v for name, v in value.items() if name not in ("cohort", "params", "panel_insets")}
            if insets is not None and "layout" not in value:
                left, right, top, bottom = List(Float(), length=4).read(insets, (*path, "panel_insets"))
                value["layout"] = declared_panel(left, right, top, bottom).to_wire()
        return super().from_wire(value, path)


type _Placed = tuple[JsonPath, Figure]


def with_children(spec: "Figure | Page | Compose") -> "list[Figure | Page | Compose]":
    """A figure, page or composite, then the figures in it."""
    if isinstance(spec, Page):
        return [spec, *(cell.figure for row in spec.rows for cell in row.cells)]
    return [spec, *(figure for row in spec.rows for figure in row)] if isinstance(spec, Compose) else [spec]


def named_files(spec: "Figure | Page | Compose") -> list[tuple[str, str]]:
    """The files a figure, page or composite names itself: what each is for, and its path as written."""
    if isinstance(spec, Compose):
        return []
    paths = [("FontFace", face.path) for face in spec.fonts]
    if isinstance(spec, Page):
        return paths
    if isinstance(spec.data, RefData):
        paths.append(("RefData", spec.data.path))
    if isinstance(spec.layout, ImagePanel):
        paths.append(("Image", spec.layout.path))
    paths.append(("Annotation overrides", spec.annotation_overrides or ""))
    paths += [("DirectLabel overrides", note.overrides or "")
              for note in spec.annotations if isinstance(note, DirectLabel)]
    return [(label, path) for label, path in paths if path]


def is_folder_name(name: str) -> bool:
    return not (name in ("", ".", "..") or set("/\\\0").intersection(name) or PureWindowsPath(name).drive)


def _check_children(children: Sequence[_Placed]) -> None:
    """Each child's id becomes a folder name and a prefix, so it must be safe and unique."""
    seen: dict[str, JsonPath] = {}
    for path, child in children:
        if not is_folder_name(child.id):
            raise SpecValueError(
                f"child id {child.id!r} must be a single non-empty relative path component", (*path, "id"))
        Str(XML_TEXT, "text without control characters").read(child.id, (*path, "id"))
        if child.id in seen:
            raise SpecValueError(
                f"duplicate child id {child.id!r}; first used at {format_path(seen[child.id])[1:]}",
                (*path, "id"))
        seen[child.id] = path
        try:
            child.check()
        except SpecValueError as error:
            raise error.under(path) from None


def check_label_files(figures: Iterable[tuple[JsonPath, Figure]]) -> None:
    """Figures that are saved together keep their moved labels in one folder, so each needs a file
    of its own. A figure and its own source may share one."""
    owners: dict[str, str] = {}
    for path, figure in figures:
        if figure.annotation_overrides is not None:
            # Every spelling of one file, on every kind of disk, is the same file.
            key = posixpath.normpath(figure.annotation_overrides).casefold()
            if owners.setdefault(key, figure.id) != figure.id:
                raise SpecValueError(
                    f"{owners[key]!r} and {figure.id!r} would both keep their moved labels in "
                    f"{figure.annotation_overrides!r}; give each figure its own file with .annotation_overrides(...)",
                    (*path, "annotation_overrides"))


class Compose(HasProps, tag="composite"):
    """A top-level grid of independently resolved Figure specs."""

    version = Enum(VERSION, default=VERSION, required=True)
    id = Str(default="composite", required=True)
    theme_ref = Str(default="house", required=True)
    gutter_pt = Nullable(Float(ge=0), required=True)
    labels = Nullable(Enum("a", "A", "1"), required=True)
    label_size_pt = Nullable(Float(gt=0), required=True)
    label_weight = Enum(400, 500, 600, 700, default=700, required=True)
    rows = List(List(Instance(Figure), min_items=1), min_items=1)

    def check(self) -> None:
        children = [(("rows", r, c), child) for r, row in enumerate(self.rows) for c, child in enumerate(row)]
        _check_children(children)
        if self.labels in ("a", "A") and len(children) > 26:
            raise SpecValueError(
                f"letter labels support at most 26 children, got {len(children)}; use '1'", ("labels",))


class PanelLetters(HasProps):
    """How a page letters its panels."""

    sequence = Enum("upper", "lower", "decimal", default="upper", required=True)
    prefix = Str(XML_TEXT, "text without control characters", default="", required=True)
    suffix = Str(XML_TEXT, "text without control characters", default="", required=True)
    size_pt = Float(gt=0, default=10.0, required=True)
    weight = Int(default=700, required=True)
    color = Str("#[0-9A-Fa-f]{6}", "a #rrggbb hex color", default="#000000", required=True)
    gap_pt = Float(ge=0, default=6.0, required=True)
    placement = Enum("outside-top-left", default="outside-top-left", required=True)


class PageCell(HasProps):
    """One panel. ``title`` is written after its letter. ``panel_label`` replaces the letter,
    None hides it, and left out it is automatic. Every cell uses up a letter either way, so later panels keep theirs."""

    figure = Instance(Figure)
    title = Str(XML_TEXT, "text without control characters", default="")
    panel_label = Nullable(
        Str(f"(?!$){XML_TEXT}", "non-empty text without control characters"), default=UNSET, required=False)


class PageRow(HasProps):
    gap_pt = Float(ge=0, default=0.0, required=True)
    cells = List(Instance(PageCell), min_items=1)


class Page(HasProps, tag="page"):
    """A fixed physical page holding rows of figures."""

    version = Enum(VERSION, default=VERSION, required=True)
    id = Str(default="page", required=True)
    size = Instance(PhysicalSize, default=PhysicalSize(8.5, 11.0, "in"), required=True)
    margins_pt = List(Float(ge=0), length=4, default=[0.0] * 4, required=True)  # left, right, top, bottom
    row_gap_pt = Float(ge=0, default=0.0, required=True)
    theme_ref = _name("a theme name", default="house", required=True)
    style = Settings(STYLE)
    checks = Settings(CHECKS)
    fonts = List(Instance(FontFace), default=[], required=True)
    panel_letters = Nullable(Instance(PanelLetters), required=True)
    rows = List(Instance(PageRow), default=[], required=True)

    def check(self) -> None:
        if self.fonts:
            check_font_faces(self.fonts)
        letters = self.panel_letters
        weights = [face.weight for face in self.fonts] or sorted(_INTER_PS_NAMES)
        if letters is not None and letters.weight not in weights:
            raise SpecValueError(
                f"expected one of {', '.join(map(str, weights))}, the weights this page's font has; "
                f"got {letters.weight}", ("panel_letters", "weight"))
        cells = [(("rows", r, "cells", c), cell)
                 for r, row in enumerate(self.rows) for c, cell in enumerate(row.cells)]
        children = [((*path, "figure"), cell.figure) for path, cell in cells]
        _check_children(children)
        check_label_files(children)
        for position, (cell_path, cell) in enumerate(cells):
            for name in ("panel_label", "title"):
                if letters is None and getattr(cell, name):
                    raise SpecValueError(
                        "cannot be set while $.panel_letters is null; the page emits no panel letters",
                        (*cell_path, name))
            if (letters is not None and letters.sequence != "decimal" and position >= 26
                    and cell.panel_label is UNSET):
                raise SpecValueError(
                    f"the {letters.sequence!r} sequence has at most 26 letters and this cell is at row-major "
                    f"position {position}; set a label, hide it with null, or use the 'decimal' sequence",
                    (*cell_path, "panel_label"))
            path, child = (*cell_path, "figure"), cell.figure
            if child.page_overflow == "clip":
                raise SpecValueError(
                    "page children must not clip; a clipped child can bleed into a neighboring slot",
                    (*path, "page_overflow"))
            for name in ("theme_ref", "fonts"):
                if getattr(child, name) != getattr(self, name):
                    raise SpecValueError(f"must equal $.{name}", (*path, name))


def from_json(value: object) -> Figure | Compose | Page:
    """The figure, composite or page in a parsed spec file."""
    if not isinstance(value, dict):
        raise SpecValueError(f"spec.json $: expected an object, got {type(value).__name__}.")
    if value.get("version") != VERSION:
        raise SpecValueError(
            f"spec.json version {value.get('version')!r} != expected {VERSION}. "
            "Save it again with this version of finalfigure.")
    kind = {"composite": Compose, "page": Page}.get(value.get("kind"), Figure)
    try:
        return kind.from_wire(value)
    except SpecValueError as error:
        raise SpecValueError(f"spec.json ${format_path(error.path)}: {error.detail}.") from None


def to_json(doc: Figure | Compose | Page) -> dict:
    return doc.to_wire()


compose_to_json = page_to_json = to_json
compose_from_json = page_from_json = from_json
