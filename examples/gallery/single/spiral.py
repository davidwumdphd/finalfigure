"""Monthly temperature change over 174 years (simulated)."""

from __future__ import annotations

import math
from random import Random

import finalfigure as ff

from sheet import NIGHT, TAU, Sheet, axis, mix, polar


def draw() -> ff.FigureBuilder:
    rng = Random(5)
    sheet = Sheet("spiral", 300, 300, frame=(0, 0, 0, 0), x=axis(-150, 150, []), y=axis(-150, 150, []), axes="")
    sheet.background(NIGHT)
    months, points = 12 * 174, []
    drift = 0.0
    for m in range(months + 1):
        year = m / 12
        drift = 0.8 * drift + rng.gauss(0, 0.055)
        warm = -0.25 + 0.12 * math.sin(year / 9) + 1.55 * (year / 174) ** 2.7
        points.append((warm + drift, TAU * (m % 12) / 12))
    paths = []
    for m in range(months):
        (a, ta), (b, tb) = points[m], points[m + 1]
        tb = tb if tb > ta else tb + TAU
        xy = [polar(46 + 46 * (a + (b - a) * s / 4), ta + (tb - ta) * s / 4) for s in range(5)]
        paths.append(([x for x, _ in xy], [y for _, y in xy], mix(("#3B2F8F", "#2A6FBB", "#2FB5A0", "#FDE68A", "#F97316", "#E11D48"), (m / months) ** 1.15)))
    for i in range(0, months, 120):
        sheet.lines(paths[i:i + 120], 0.85, opacity=0.85)
    for value, r in ((0, 46), (1, 92), (1.5, 115)):
        ring = [polar(r, TAU * i / 120) for i in range(121)]
        sheet.line([x for x, _ in ring], [y for _, y in ring], "#F8FAFC", 0.6, opacity=0.55)
        sheet.text(f"{value:g}°", 0, r, "#F8FAFC", 7.5, "center", 600, dy=-6)
    for i, name in enumerate(("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")):
        x, y = polar(136, TAU * i / 12)
        sheet.text(name, x, y, "#CBD5E1", 8, "center", 600)
    return sheet.build()
