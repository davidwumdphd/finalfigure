"""Apply explicit figure styles before marks and text are measured."""

from dataclasses import replace

from finalfigure.spec.nodes import (
    BandScale,
    DeclaredPanel,
    Figure,
    ImagePanel,
    Line,
    LinearScale,
    LogScale,
    Point,
    TemporalScale,
    Text,
)
from finalfigure.theme import ResolvedTheme


def validate_style_figure(fig: Figure) -> None:
    """Reject unsupported layout families instead of silently ignoring styles."""
    if not isinstance(fig.layout, DeclaredPanel):
        raise ValueError("style settings need a plot whose script sets .frame(...)")
    if not fig.layers or any(
        not isinstance(layer.mark, (Point, Line, Text)) or layer.transforms
        for layer in fig.layers
    ):
        raise ValueError(
            "style settings need a plot of only points, lines and text, without a fit or summary"
        )
    for channel in ("x", "y"):
        scale = fig.scales.get(channel)
        if isinstance(scale, BandScale):
            continue
        if not isinstance(scale, (LinearScale, LogScale, TemporalScale)) or any(
            getattr(scale, field) is None
            for field in ("domain", "ticks", "tick_labels")
        ):
            raise ValueError(
                f"style settings need a range, ticks and tick labels for the {channel} axis, "
                "set with .scale(...)"
            )


def apply_figure_style(fig: Figure, theme: ResolvedTheme) -> tuple[Figure, ResolvedTheme]:
    """Clone only styled marks; authored declarations remain untouched."""
    if not fig.style:
        return fig, theme
    settings = fig.style
    if not isinstance(fig.layout, ImagePanel):
        validate_style_figure(fig)
    theme_values = {
        key: value for key, value in settings.items()
        if key not in {"point_radius_pt", "line_width_pt"}
    }
    # An annotation-size override must not implicitly resize axis ticks.
    theme_values.setdefault(
        "tick_label_size_pt",
        theme.label_size_pt if theme.tick_label_size_pt is None else theme.tick_label_size_pt,
    )
    if "point_radius_pt" in settings:
        theme_values["marker_r"] = settings["point_radius_pt"]
    styled_theme = replace(theme, **theme_values)
    layers = []
    for layer in fig.layers:
        mark = layer.mark
        if isinstance(mark, Point) and "point_radius_pt" in settings:
            mark = mark.clone(r=settings["point_radius_pt"], series_r={})
        elif isinstance(mark, Line) and "line_width_pt" in settings:
            mark = mark.clone(width=settings["line_width_pt"], series_width={})
        elif isinstance(mark, Text) and "label_size_pt" in settings:
            mark = mark.clone(size=settings["label_size_pt"])
        layers.append(layer.clone(mark=mark) if mark is not layer.mark else layer)
    return fig.clone(layers=layers), styled_theme


def axis_theme(theme: ResolvedTheme) -> ResolvedTheme:
    """The guides share one text-size token; adapt it only for axis builders."""
    if theme.tick_label_size_pt is None:
        return theme
    return replace(theme, label_size_pt=theme.tick_label_size_pt)
