"""A forest plot recipe for finalfigure."""

from collections.abc import Sequence

import finalfigure as ff


def forest(
    plot: ff.FigureBuilder,
    *,
    category: str,
    estimate: str,
    low: str,
    high: str,
    order: Sequence[str],
    reference: float | None = 0,
) -> ff.FigureBuilder:
    """Add supplied estimates and intervals to a figure, one row per category.

    category, estimate, low and high are column names. order lists the category
    names from top to bottom. reference sets the position of a vertical line.
    Use None to leave the line out.
    """
    if reference is not None:
        plot = plot.add(ff.rule(color="#94a3b8", dash=(4, 2)), x=ff.val(reference))
    return (
        plot.add(
            ff.segment(width=1.5, ink="#265fa6", cap=5),
            key=category,
            x=low,
            x2=high,
            y=category,
        )
        .add(ff.point(r=3.5, fill="#265fa6"), key=category, x=estimate, y=category)
        .scale(y=ff.band(list(order)))
    )
