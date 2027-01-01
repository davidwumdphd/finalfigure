"""Read a figure's axis, legend and grid guides. Among guides for one axis, the last value
given for an option wins."""

from dataclasses import replace

from finalfigure.geom import RGB, Group, Path
from finalfigure.resolve.pipeline import ResolvedFigure
from finalfigure.spec.nodes import Figure, Guide
from finalfigure.theme import ResolvedTheme, hex_rgb

# The size of a grid legend's labels, and its distance from the panel edges.
_LEGEND_GRID_LABEL_PT = 12.0
_LEGEND_GRID_DY = 40.0
_LEGEND_GRID_BELOW_DY = 30.0


def _guides(fig: Figure, kind: str, channel: str = "") -> list[Guide]:
    return [g for g in fig.guides if g.kind == kind and channel in ("", g.channel)]


def _option(fig: Figure, kind: str, channel: str, name: str, default: object = None) -> object:
    for guide in reversed(_guides(fig, kind, channel)):
        value = getattr(guide, name)
        if value is not None:
            return value
    return default


def _themed(fig: Figure, th: ResolvedTheme, kind: str, channel: str,
            names: dict[str, str]) -> ResolvedTheme:
    """``th`` with the guide options in ``names`` (option -> theme field) that are set."""
    given = {field: _option(fig, kind, channel, name) for name, field in names.items()}
    changes = {field: float(value) for field, value in given.items() if value is not None}
    return replace(th, **changes) if changes else th


def _legend_suppressed(fig: Figure) -> bool:
    return bool(_guides(fig, "legend", "none"))


def _axes_suppressed(fig: Figure) -> bool:
    return bool(_guides(fig, "axis", "none"))


def _legend_title(fig: Figure, default: str) -> str:
    return _option(fig, "legend", "", "title", default)


def _legend_title_size(fig: Figure, default: float) -> float:
    return float(_option(fig, "legend", "", "title_size", default))


def _legend_theme(fig: Figure, th: ResolvedTheme) -> ResolvedTheme:
    return _themed(fig, th, "legend", "", {"label_size": "legend_text_size_pt"})


def _legend_levels(fig: Figure, ir1: ResolvedFigure) -> list[str]:
    """The groups the legend lists: the ones its guide names, or all of them."""
    names = list(dict.fromkeys(map(str, _option(fig, "legend", "", "values") or ir1.sorted_orgs)))
    unknown = [name for name in names if name not in ir1.color]
    if unknown:
        raise ValueError(f"legend values {unknown!r} are not groups; choose from {list(ir1.sorted_orgs)!r}")
    return names


def _legend_orient(fig: Figure) -> str:
    """Where the author put the legend, or "" to follow the theme."""
    return next((g.orient for g in reversed(_guides(fig, "legend")) if g.channel != "none" and g.orient), "")


def _label_angle(fig: Figure, channel: str) -> float:
    return next((float(g.label_angle) for g in reversed(_guides(fig, "axis", channel))
                 if g.label_angle), 0.0)


def _x_label_flush(fig: Figure) -> bool:
    """Whether the end tick labels stay inside the panel."""
    return _option(fig, "axis", "x", "label_flush") is True


def _grid_control(fig: Figure) -> tuple[set[str], RGB | None, tuple[float, ...]]:
    """The axes without gridlines, and the gridlines' own color and dash if set."""
    hidden: set[str] = set()
    color = None
    dash: tuple[float, ...] = ()
    for g in _guides(fig, "grid"):
        hidden.update(("x", "y") if g.channel == "none" else (g.channel,))
        if g.title:
            color = hex_rgb(g.title)
        if g.grid_dash:
            dash = tuple(float(v) for v in g.grid_dash)
    return hidden, color, dash


_TICK_OPTIONS = {"tick_length": "tick_len_pt", "tick_width": "tick_width_pt"}


def _ticks_sized(fig: Figure, channel: str) -> bool:
    return any(_option(fig, "axis", channel, name) is not None for name in _TICK_OPTIONS)


def _tick_theme(fig: Figure, th: ResolvedTheme, channel: str) -> ResolvedTheme:
    """An axis can request ticks by showing them or specifying their size."""
    ticks = _option(fig, "axis", channel, "ticks")
    if ticks is None:
        ticks = th.show_ticks or _ticks_sized(fig, channel)
    if ticks != th.show_ticks:
        th = replace(th, show_ticks=bool(ticks))
    return _themed(fig, th, "axis", channel, _TICK_OPTIONS) if th.show_ticks else th


def _y_axis_theme(fig: Figure, th: ResolvedTheme) -> ResolvedTheme:
    """``th`` with the y-axis guide's ticks, gaps and label size."""
    th = _themed(fig, _tick_theme(fig, th, "y"), "axis", "y", {
        "title_gap": "title_gap_pt", "label_size": "label_size_pt",
    })
    gap = _option(fig, "axis", "y", "label_gap")
    return th if gap is None else replace(th, tick_gap_pt=float(gap) - th.tick_len_pt)


def _reject_undrawn_ticks(fig: Figure, channel: str, axis: Group) -> None:
    """Fail when an axis guide sizes tick marks that this axis does not draw."""
    if _option(fig, "axis", channel, "ticks") is False:
        return  # A separate guide can hide sized ticks and restore them later.
    # The first line is the axis itself.
    if _ticks_sized(fig, channel) and sum(isinstance(item, Path) for _, item in axis.items) < 2:
        raise ValueError(f"the {channel} axis draws no tick marks, so tick_length and tick_width have no effect")
