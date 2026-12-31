"""Named color palettes for explicit, reproducible scale authoring.

Categorical palettes keep their native order and never recycle or interpolate
colors. Continuous palettes use the engine's piecewise-linear sRGB interpolation.
Returned hex tuples can be passed directly to ``categorical`` or ``sequential``.
"""

from numbers import Integral
from types import MappingProxyType

from finalfigure.scales.color import SequentialColorScale


_CATEGORICAL = MappingProxyType({
    # Terms for every palette: assets/THIRD-PARTY.txt.
    # Seven-color selection from https://jfly.uni-koeln.de/color/.
    "okabe_ito": (
        "#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9",
        "#000000",
    ),
    # CARTOColors native 12-color arrays, including the final neutral color.
    # https://github.com/CartoDB/CartoColor/blob/master/src/carto.ts
    # Attribution and license: assets/palettes/CARTO-ATTRIBUTION.txt.
    "carto_prism": (
        "#5F4690", "#1D6996", "#38A6A5", "#0F8554", "#73AF48", "#EDAD08",
        "#E17C05", "#CC503E", "#94346E", "#6F4070", "#994E95", "#666666",
    ),
    "carto_bold": (
        "#7F3C8D", "#11A579", "#3969AC", "#F2B701", "#E73F74", "#80BA5A",
        "#E68310", "#008695", "#CF1C90", "#F97B72", "#4B4B8F", "#A5AA99",
    ),
    # Modern Tableau 10, distinct from the classic Matplotlib tab10.
    # https://github.com/d3/d3-scale-chromatic/blob/main/src/categorical/Tableau10.js
    "tableau10": (
        "#4E79A7", "#F28E2C", "#E15759", "#76B7B2", "#59A14F", "#EDC949",
        "#AF7AA1", "#FF9DA7", "#9C755F", "#BAB0AB",
    ),
    # Classic Tableau 20: ten dark/light pairs in native order.
    # https://github.com/matplotlib/matplotlib/blob/main/lib/matplotlib/_cm.py
    "tableau20": (
        "#1F77B4", "#AEC7E8", "#FF7F0E", "#FFBB78", "#2CA02C", "#98DF8A",
        "#D62728", "#FF9896", "#9467BD", "#C5B0D5", "#8C564B", "#C49C94",
        "#E377C2", "#F7B6D2", "#7F7F7F", "#C7C7C7", "#BCBD22", "#DBDB8D",
        "#17BECF", "#9EDAE5",
    ),
    "carto_safe": (
        "#88CCEE", "#CC6677", "#DDCC77", "#117733", "#332288", "#AA4499",
        "#44AA99", "#999933", "#882255", "#661100", "#6699CC", "#888888",
    ),
})

# ColorBrewer RdBu stops, red at the low endpoint and blue at the high endpoint. Color
# specifications and designs developed by Cynthia Brewer (http://colorbrewer.org/).
# https://github.com/d3/d3-scale-chromatic/blob/main/src/diverging/RdBu.js
_CONTINUOUS = MappingProxyType({
    "redblue": (
        "#67001F", "#B2182B", "#D6604D", "#F4A582", "#FDDBC7", "#F7F7F7",
        "#D1E5F0", "#92C5DE", "#4393C3", "#2166AC", "#053061",
    ),
    "redblue_soft": (
        "#B2182B", "#EF8A62", "#FDDBC7", "#F7F7F7", "#D1E5F0", "#67A9CF",
        "#2166AC",
    ),
})


def palette_names(*, kind: str | None = None) -> tuple[str, ...]:
    """List names, optionally restricted to ``categorical`` or ``continuous``."""
    if kind is None:
        return (*_CATEGORICAL, *_CONTINUOUS)
    if kind == "categorical":
        return tuple(_CATEGORICAL)
    if kind == "continuous":
        return tuple(_CONTINUOUS)
    raise ValueError(
        f"unknown palette kind {kind!r}; choose 'categorical' or 'continuous'"
    )


def palette(name: str, n: int | None = None, *, reverse: bool = False) -> tuple[str, ...]:
    """Return a named palette as immutable uppercase hex colors.

    Without ``n``, return all native colors or continuous stops. For categorical
    palettes, ``n`` selects the native prefix and raises if it exceeds capacity.
    For continuous palettes, ``n`` samples the full ramp at equally spaced points
    and must be at least two. ``reverse`` reverses the resulting selection.

    A palette supplies colors, not category identity or a numeric domain. Declare
    category levels and continuous limits explicitly to share them across figures.
    """
    if not isinstance(name, str):
        raise TypeError("palette name must be a string; call palette_names() for choices")
    if name in _CATEGORICAL:
        colors = _CATEGORICAL[name]
        categorical = True
    elif name in _CONTINUOUS:
        colors = _CONTINUOUS[name]
        categorical = False
    else:
        raise ValueError(
            f"unknown palette {name!r}; choose one of: {', '.join(palette_names())}"
        )
    if not isinstance(reverse, bool):
        raise TypeError("palette reverse must be a boolean")
    if n is not None:
        if isinstance(n, bool) or not isinstance(n, Integral):
            raise TypeError("palette n must be an integer or None")
        if n < 1:
            raise ValueError("palette n must be positive")
        if categorical:
            if n > len(colors):
                raise ValueError(
                    f"palette {name!r} has {len(colors)} categorical colors, got n={n}; "
                    "choose a larger palette or provide explicit colors"
                )
            colors = colors[:n]
        else:
            if n < 2:
                raise ValueError("continuous palette n must be at least 2")
            ramp = SequentialColorScale.from_hex((0.0, 1.0), colors)
            sampled = []
            for i in range(n):
                color = ramp(i / (n - 1))
                sampled.append(
                    "#{:02X}{:02X}{:02X}".format(
                        round(color.r * 255), round(color.g * 255), round(color.b * 255)
                    )
                )
            colors = tuple(sampled)
    return colors[::-1] if reverse else colors
