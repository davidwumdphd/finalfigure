"""Seeds placed by the golden angle."""

from __future__ import annotations

import math

import finalfigure as ff

from sheet import Sheet, axis, mix, polar


def draw() -> ff.FigureBuilder:
    n, golden = 1100, math.pi * (3 - math.sqrt(5))
    sheet = Sheet("sunflower", 300, 300, frame=(0, 0, 0, 0), x=axis(-150, 150, []), y=axis(-150, 150, []), axes="")
    for band in range(22):
        part = range(band * n // 22, (band + 1) * n // 22)
        spots = [polar(4.18 * math.sqrt(i + 0.5), i * golden) for i in part]
        t = band / 21
        sheet.points([x for x, _ in spots], [y for _, y in spots],
                     mix(("#3B0A2A", "#86198F", "#E11D48", "#F97316", "#FBBF24", "#FDE68A"), t), 1.5 + 2.9 * math.sin(math.pi * (0.12 + 0.72 * t)))
    return sheet.build()
