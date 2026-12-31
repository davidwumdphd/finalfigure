"""Place one plot between its axis labels and its legend on a page of fixed size.

Coordinates are points, y down.
"""

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from finalfigure.geom import Rect
from finalfigure.text import measure_pt
from finalfigure.theme import ResolvedTheme

# Mirror Vega's one-em estimated title extent.
_VEGA_Y_TITLE_OUTSET_PT = 2.0


@dataclass(frozen=True)
class RectSides:
    """The space on each side of a rect, in points."""

    left: float
    right: float
    top: float
    bottom: float


# Rounding slack only: aligned panels must share an identical rect.
_TARGET_EPS_PT = 1e-9


@dataclass(frozen=True)
class PanelTarget:
    """The panel extent a caller asks for on each axis: ``x`` is (x, w), ``y`` is (y, h).

    An axis left unset is one the caller is not aligning; the layout computes it.
    """

    x: tuple[float, float] | None = None
    y: tuple[float, float] | None = None

    def __post_init__(self) -> None:
        if self.x is None and self.y is None:
            raise ValueError(
                "PanelTarget must constrain at least one axis; a target that "
                "constrains neither would be honored vacuously by every "
                "resolver and would let a Page claim an alignment it never made"
            )
        for name, axis in (("x", self.x), ("y", self.y)):
            if axis is None:
                continue
            origin, extent = axis
            if not (math.isfinite(origin) and math.isfinite(extent) and extent > 0):
                raise ValueError(
                    f"PanelTarget.{name} must be finite with a positive "
                    f"extent, got {axis!r}"
                )


@dataclass(frozen=True)
class PanelReport:
    """The answer to one ``PanelTarget``, all measured in one evaluation."""

    panel: Rect  # the panel drawn
    honored: bool  # every axis asked for came back exactly as asked
    required: RectSides  # the inset each side needs at the size asked for
    usable: Rect  # the page minus its margins


@dataclass
class PanelRequest:
    """A target and the slot its answer lands in. ``report`` stays None when the
    resolver that drew the figure cannot place its panel on request."""

    target: PanelTarget
    report: PanelReport | None = None


def _available_insets(usable: Rect, target: Rect) -> RectSides:
    """Per-side space a target leaves inside ``usable``; negative where it overhangs."""
    return RectSides(
        left=target.x - usable.x,
        right=(usable.x + usable.w) - (target.x + target.w),
        top=target.y - usable.y,
        bottom=(usable.y + usable.h) - (target.y + target.h),
    )


_X_SIDES: tuple[str, ...] = ("left", "right")
_Y_SIDES: tuple[str, ...] = ("top", "bottom")


def _constrained_sides(target: PanelTarget) -> tuple[str, ...]:
    """The sides a target asks about, always in the same order."""
    sides: tuple[str, ...] = ()
    if target.x is not None:
        sides += _X_SIDES
    if target.y is not None:
        sides += _Y_SIDES
    return sides


def left_band(font: bytes, labels: Iterable[str], th: ResolvedTheme) -> float:
    """The width of a y axis: tick marks, labels and title."""
    lines = [line for label in labels for line in label.split("\n")]
    band = th.tick_len_pt
    if lines:
        band += th.tick_gap_pt + max(measure_pt(font, line, th.label_size_pt) for line in lines)
    return band + (th.title_gap_pt + th.title_size_pt + _VEGA_Y_TITLE_OUTSET_PT)


def bottom_band(font: bytes, labels: Iterable[str], th: ResolvedTheme, angle_deg: float = 0.0) -> float:
    """The height of an x axis: tick marks, labels turned by ``angle_deg``, and title. Upright
    labels take one em, as in Vega, not Inter's taller line."""
    size = th.label_size_pt
    extent = size
    if angle_deg:
        angle = math.radians(angle_deg)
        widest = max((measure_pt(font, label, size) for label in labels), default=0.0)
        extent = abs(widest * math.sin(angle)) + abs(size * math.cos(angle))
    return th.tick_len_pt + th.tick_gap_pt + extent + (th.title_gap_pt + th.title_size_pt)


def place_panel(
    page_w: float, page_h: float, margin: float, left: Callable[[float], float], *,
    right: float, top: float, bottom: float, legend_h: float = 0.0,
    request: PanelRequest | None = None,
) -> Rect:
    """The largest plot that leaves the given space on each side, inside the page margins.

    ``left`` takes the plot's height, because a taller number axis can have more labels.
    Nothing else depends on the plot, so one pass is exact.

    A ``request`` is answered at the size it asks for. If the space needed there fits, the
    plot is exactly the target. If not, the figure keeps its own layout and the report says
    what the target would have needed. A plot is never moved part of the way: a slightly
    shorter one can need a wider label band.
    """
    usable = Rect(margin, margin, page_w - 2 * margin, page_h - 2 * margin)

    def across(height: float) -> tuple[float, float]:
        band = left(height)
        return usable.x + band, usable.w - right - band

    down = usable.y + top, usable.h - top - bottom
    y, h = down
    x, w = across(h)
    if request is not None:
        target = request.target
        ty, th = target.y or down
        tx, tw = target.x or across(th)
        required = RectSides(left(th), right, top, bottom)
        available = _available_insets(usable, Rect(tx, ty, tw, th))
        honored = legend_h <= th + _TARGET_EPS_PT and all(
            getattr(required, side) <= getattr(available, side) + _TARGET_EPS_PT
            for side in _constrained_sides(target)
        )
        if honored:
            x, y, w, h = tx, ty, tw, th
        request.report = PanelReport(Rect(x, y, w, h), honored, required, usable)

    if w <= 0.0 or h <= 0.0:
        raise ValueError(
            f"layout leaves a {w:.3f}x{h:.3f}pt panel; enlarge "
            "the figure or reduce its axes, titles, or legend"
        )
    if legend_h > h + _TARGET_EPS_PT:
        raise ValueError(
            f"right legend height {legend_h:.3f}pt exceeds the {h:.3f}pt panel height; "
            "enlarge the figure, shorten or suppress the legend, or declare a custom frame"
        )
    return Rect(x, y, w, h)
