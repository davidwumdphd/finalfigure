"""Three years of daily training (simulated)."""

from __future__ import annotations

import math
from datetime import date
from random import Random

import finalfigure as ff

from sheet import INK, SLATE, Sheet, axis, mix


def draw() -> ff.FigureBuilder:
    rng = Random(24)
    sheet = Sheet("calendar", 460, 200, frame=(4, 4, 4, 4), x=axis(-4, 53.4, []), y=axis(25.0, -1.6, []), axes="")
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    x0, y0, colors = [], [], []
    fitness = 0.12
    for y, year in enumerate((2023, 2024, 2025)):
        first = date(year, 1, 1)
        for day in range((date(year + 1, 1, 1) - first).days):
            week, wday = divmod(day + first.weekday(), 7)
            fitness += 0.0006
            effort = fitness + 0.22 * math.sin(day / 58 + y) + (0.28 if wday in (5, 6) else 0) + rng.gauss(0, 0.2)
            rest = rng.random() < 0.24 or (y == 1 and 150 < day < 171)
            x0.append(week)
            y0.append(y * 8.4 + wday)
            colors.append("#EEF2F7" if rest else mix(("#D1FAE5", "#6EE7B7", "#10B981", "#047857", "#064E3B"), round(effort, 2)))
        sheet.text(str(year), -0.8, y * 8.4 + 3.5, INK, 9, "right", 700)
    sheet.rects([x + 0.07 for x in x0], [x + 0.93 for x in x0], [y + 0.07 for y in y0], [y + 0.93 for y in y0], colors, corner_radius=1.2)
    for m, name in enumerate(months):
        sheet.text(name, 0.6 + m * 52.5 / 12, -0.8, SLATE, 7.5)
    return sheet.build()
