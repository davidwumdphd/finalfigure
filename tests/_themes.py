"""The plain theme the engine tests and the self-authored fixtures draw with.

Its values are frozen: the fixtures' reference renderings were matched against them.
"""

from finalfigure.geom import RGB
from finalfigure.theme import ResolvedTheme, hex_rgb, register_theme

PALETTE = (
    RGB(0.0, 0.447, 0.698),
    RGB(0.835, 0.369, 0.0),
    RGB(0.0, 0.620, 0.451),
    RGB(0.800, 0.475, 0.655),
    RGB(0.337, 0.706, 0.914),
    RGB(0.941, 0.894, 0.259),
)


def theme_reference() -> ResolvedTheme:
    return ResolvedTheme(
        clip_marks=False,
        palette=PALETTE,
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


register_theme("reference", theme_reference)
