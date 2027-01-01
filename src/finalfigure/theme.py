"""Resolved themes and the engine theme registry.

A ``ResolvedTheme`` carries concrete RGB palettes + element sizes in pt: exactly what
the resolve passes read. The engine registers ``default``, ``publication``,
``presentation``, ``monochrome``, and ``editorial`` here; figure packs can register
additional concrete factories without creating an engine-to-pack import.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from finalfigure.geom import RGB


def hex_rgb(h: str) -> RGB:
    """``#rrggbb`` as the 0 to 1 color that drawings use."""
    s = h.removeprefix("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", s):
        raise ValueError(f"expected a color like #2563eb, got {h!r}")
    return RGB(int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0)


# --- theme registry (engine hook) ------------------------------------------
# ``resolve()`` looks up a figure's theme_ref here (an explicit theme= overrides).
# Packages built on the engine add their themes here when imported.
_THEME_REGISTRY: dict[str, "Callable[[], ResolvedTheme]"] = {}


def register_theme(name: str, factory: "Callable[[], ResolvedTheme]") -> None:
    _THEME_REGISTRY[name] = factory


def resolve_theme(theme_ref: str) -> "ResolvedTheme":
    """Build the registered theme named by ``theme_ref``."""
    try:
        factory = _THEME_REGISTRY[theme_ref]
    except KeyError:
        available = ", ".join(sorted(_THEME_REGISTRY))
        raise ValueError(
            f"unknown theme {theme_ref!r}; registered themes: {available}"
        ) from None
    return factory()


@dataclass(frozen=True)
class ResolvedTheme:
    palette: tuple[RGB, ...]
    ink: RGB
    axis_gray: RGB
    leader_gray: RGB
    label_size_pt: float
    title_size_pt: float
    marker_r: float
    tick_len_pt: float
    tick_gap_pt: float
    title_gap_pt: float
    mark_padding_pt: float
    leader_width_pt: float
    page_margin_pt: float
    swatch_pt: float = 8.0
    legend_gap_pt: float = 10.0
    legend_text_gap_pt: float = 5.0
    legend_row_extra_pt: float = 4.0
    # Style tokens beyond the basic scatter set, defaulted so a theme may omit them.
    gridline_color: RGB = RGB(0.0, 0.0, 0.0)
    gridline_width_pt: float = 0.5
    bar_stroke_color: RGB = RGB(0.0, 0.0, 0.0)
    bar_stroke_width_pt: float = 1.0
    # Area fill. 1.0 matches Vega's solid fill; lower values let gridlines bleed
    # through. Per-mark ``Area.fill_opacity`` overrides.
    area_fill_opacity: float = 1.0
    # Dot ring + circle legend swatch. Default OFF (width 0 -> no ring; square
    # swatch). Visual-only: neither moves a dot's centre.
    dot_stroke_color: RGB = RGB(0.0, 0.0, 0.0)
    dot_stroke_width_pt: float = 0.0
    swatch_circle: bool = False
    # Figure styles derive an axis-only theme, preserving the historic default
    # where ticks use label_size_pt while allowing annotation size independence.
    tick_label_size_pt: float | None = None
    axis_width_pt: float = 1.0
    # None draws ticks as thick as the axis line.
    tick_width_pt: float | None = None
    # True cycles the palette. False requires an explicit larger palette instead
    # of assigning duplicate category colors.
    recycle_colors: bool = True
    # Opt-in legend typography; None preserves historical label-size behavior.
    legend_text_size_pt: float | None = None
    # How far a y-axis title sits beyond its padding. 2 matches Vega's default axes;
    # the house styles use 0.
    y_title_outset_pt: float = 2.0
    # Legend names in one row above the plot, where the row fits; else a list at the right.
    legend_row: bool = False
    # The strip behind each facet panel's name and the box around the panel; None draws neither.
    facet_strip: RGB | None = None
    facet_box: RGB | None = None
    clip_marks: bool = True
    # The weight of axis titles, and its font, which is set once the figure's fonts are read.
    title_weight: int = 400
    title_font: bytes | None = field(default=None, repr=False)
    gridlines: bool = True
    round_bars: bool = True
    # White dots with an outline in their own color.
    open_dots: bool = False
    # The color of a frame around a page and of the lines between its panels; None draws neither.
    page_lines: RGB | None = None
    y_label_first_line: bool = False
    show_ticks: bool = True

    def color_for(self, sorted_orgs: tuple[str, ...]) -> dict[str, RGB]:
        """Categorical org -> RGB by position in sorted order (modular)."""
        n = len(self.palette)
        if not self.recycle_colors and len(sorted_orgs) > n:
            raise ValueError(
                f"theme palette has {n} colors for {len(sorted_orgs)} categories; "
                "set color=ff.categorical(range=[...]) with more colors, "
                "or color=ff.sequential(...) if the column holds measurements"
            )
        return {org: self.palette[i % n] for i, org in enumerate(sorted_orgs)}


_DEFAULT_PALETTE: tuple[RGB, ...] = (
    RGB(0.0, 0.447, 0.698),
    RGB(0.835, 0.369, 0.0),
    RGB(0.0, 0.620, 0.451),
    RGB(0.800, 0.475, 0.655),
    RGB(0.337, 0.706, 0.914),
    RGB(0.941, 0.894, 0.259),
)


def theme_default() -> ResolvedTheme:
    """General-purpose theme available whenever the engine is imported."""
    return ResolvedTheme(
        palette=_DEFAULT_PALETTE,
        ink=RGB(0.1, 0.1, 0.12),
        axis_gray=RGB(0.2, 0.2, 0.2),
        leader_gray=RGB(0.45, 0.45, 0.48),
        label_size_pt=9.0,
        title_size_pt=10.0,
        marker_r=3.5,
        tick_len_pt=4.0,
        tick_gap_pt=3.0,
        title_gap_pt=4.0,
        mark_padding_pt=1.5,
        leader_width_pt=0.75,
        page_margin_pt=12.0,
        gridline_color=hex_rgb("#e2e8f0"),
    )


register_theme("default", theme_default)


def theme_publication() -> ResolvedTheme:
    """Compact publication chrome with the seven-color Okabe-Ito selection.

    Mark sizes explicitly authored in a figure keep their values. ``marker_r``
    is a resolver default; profiles can author coordinated point and line sizes.
    """
    from finalfigure.palettes import palette  # noqa: PLC0415

    return replace(
        theme_default(),
        palette=tuple(hex_rgb(color) for color in palette("okabe_ito")),
        marker_r=2.6,
        legend_text_size_pt=9.0,
        axis_width_pt=0.6,
        gridline_width_pt=0.35,
        bar_stroke_width_pt=0.0,
        recycle_colors=False,
    )


def theme_presentation() -> ResolvedTheme:
    """Larger type and chrome for figures viewed on a screen."""
    return replace(
        theme_publication(),
        label_size_pt=13.0,
        title_size_pt=15.0,
        legend_text_size_pt=12.0,
        marker_r=3.8,
        axis_width_pt=0.9,
        gridline_width_pt=0.5,
    )


def theme_monochrome() -> ResolvedTheme:
    """Publication chrome and black marks for a single series.

    Multiple series need explicitly authored shapes, line patterns, or direct
    labels; this theme alone does not distinguish categories.
    """
    return replace(
        theme_publication(),
        palette=(RGB(0.0, 0.0, 0.0),),
        ink=RGB(0.0, 0.0, 0.0),
    )


def theme_editorial() -> ResolvedTheme:
    """Publication chrome in cool slate, with a four-color restrained palette.

    Order: blue, crimson, navy, slate grey. Every pair stays distinguishable under
    simulated protan, deutan, and tritan vision. The grey is under 3:1 against
    white, so a fourth series needs its legend or a direct label. A lighter blue
    is deliberately absent: it could not be told from the grey.
    """
    return replace(
        theme_publication(),
        palette=tuple(hex_rgb(c) for c in ("#0072B2", "#B81D24", "#0F2B4C", "#8A99A8")),
        ink=hex_rgb("#1A1A1A"),
        axis_gray=hex_rgb("#3A4350"),
        leader_gray=hex_rgb("#8A99A8"),
        gridline_color=hex_rgb("#DCE2E8"),
    )


def theme_house() -> ResolvedTheme:
    """House style at true print size: the look new figures get. See docs/STYLE.md."""
    ink = hex_rgb("#0F172A")
    return replace(
        theme_default(),
        palette=tuple(
            hex_rgb(c)
            for c in (
                "#3969AC", "#E68310", "#11A579", "#7F3C8D", "#BE123C",
                "#008695", "#E73F74", "#4B4B8F", "#64748B",
            )
        ),
        ink=ink,
        leader_gray=hex_rgb("#64748B"),
        label_size_pt=7.0,
        title_size_pt=8.0,
        legend_text_size_pt=7.0,
        marker_r=2.6,
        tick_len_pt=3.0,
        tick_gap_pt=2.25,
        title_gap_pt=3.0,
        axis_width_pt=0.75,
        gridline_width_pt=0.375,
        bar_stroke_color=ink,
        bar_stroke_width_pt=0.75,
        swatch_circle=True,
        dot_stroke_color=ink,
        dot_stroke_width_pt=0.5,
        legend_row=True,
        facet_strip=hex_rgb("#E2E8F0"),
        facet_box=hex_rgb("#94A3B8"),
        y_title_outset_pt=0.0,
        recycle_colors=False,
    )


def theme_house_dots() -> ResolvedTheme:
    """``house`` with dots outlined as heavily as bars."""
    house = theme_house()
    return replace(house, dot_stroke_color=house.ink, dot_stroke_width_pt=0.75)


def theme_nature() -> ResolvedTheme:
    """``house`` with the text sizes Nature asks for: 5 to 7 points."""
    return replace(theme_house(), label_size_pt=6.0, title_size_pt=7.0, legend_text_size_pt=6.0)


def theme_science() -> ResolvedTheme:
    """``house`` with the text size Science Advances asks for: 8 points."""
    return replace(theme_house(), label_size_pt=8.0, title_size_pt=8.0, legend_text_size_pt=8.0)


def theme_nejm() -> ResolvedTheme:
    """Like figures in the New England Journal of Medicine: bold axis titles, no gridlines, plain
    bars, open dots, and a page framed and ruled into panels."""
    ink = hex_rgb("#1A1A1A")
    return replace(
        theme_house(),
        palette=tuple(hex_rgb(c) for c in (
            "#C2452D", "#5678B8", "#5E9A4B", "#E0982F", "#7A5AA6", "#3C9AA0", "#8C5A3C", "#6B7280",
        )),
        ink=ink,
        axis_gray=ink,
        title_size_pt=7.5,
        title_weight=700,
        gridlines=False,
        bar_stroke_width_pt=0.0,
        round_bars=False,
        dot_stroke_color=ink,
        dot_stroke_width_pt=1.0,
        open_dots=True,
        swatch_circle=False,
        facet_strip=hex_rgb("#EDEDED"),
        facet_box=ink,
        page_lines=ink,
    )


register_theme("house", theme_house)
register_theme("house_dots", theme_house_dots)
register_theme("publication", theme_publication)
register_theme("presentation", theme_presentation)
register_theme("monochrome", theme_monochrome)
register_theme("editorial", theme_editorial)
register_theme("nature", theme_nature)
register_theme("science", theme_science)
register_theme("nejm", theme_nejm)
