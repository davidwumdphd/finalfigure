"""Simulated variants replacing one another: cases as a stream, and each one's share."""

from __future__ import annotations

import math

import finalfigure as ff

from sheet import BLUE, CRIMSON, GREEN, INK, LINE, MUTED, ORANGE, PURPLE, SLATE, TEAL, Sheet, axis, mix

# Name: peak week, width, height, color.
VARIANTS = {
    "Ancestral": (10, 8.0, 36, MUTED), "Alder": (30, 6.0, 52, BLUE), "Birch": (45, 5.0, 34, TEAL),
    "Cedar": (59, 6.0, 78, GREEN), "Dogwood": (78, 4.6, 118, ORANGE), "Elm": (93, 6.2, 74, CRIMSON), "Fir": (108, 6.6, 58, PURPLE),
}
WEEKS = [i / 2 for i in range(241)]
DATES = {0: "2020", 26: "Jul", 52: "2021", 78: "Jul", 104: "2022"}


def cases(name: str, week: float) -> float:
    peak, width, height, _ = VARIANTS[name]
    fade = 1.94 if week > peak else 1.25
    return height * math.exp(-(((week - peak) / (width * fade)) ** 2)) * (1 + 0.05 * math.sin(week * 0.9 + peak)) + 0.12


TOTAL = [sum(cases(name, week) for name in VARIANTS) for week in WEEKS]


def stream() -> ff.FigureBuilder:
    sheet = Sheet("stream", 440, 168, frame=(34, 6, 6, 4), x=axis(0, 120, []), y=axis(-78, 78, []), axes="")
    sheet.up(list(DATES), [-78] * len(DATES), [78] * len(DATES), LINE, 0.5)
    base, names = [-t / 2 for t in TOTAL], []
    for name, (peak, *_, color) in VARIANTS.items():
        top = [b + cases(name, week) for b, week in zip(base, WEEKS, strict=True)]
        sheet.area(WEEKS, base, top, color)
        sheet.line(WEEKS, top, "#FFFFFF", 0.6)
        at = WEEKS.index(peak)
        names.append((name, peak, (base[at] + top[at]) / 2))
        base = top
    for name, x, y in names:
        sheet.text(name, x, y, "#FFFFFF", 7, "center", 600)
    sheet.up([0], [-50], [50], INK, 0.75)
    sheet.text("100 cases per 100,000", 0, 0, SLATE, 6, "center", dx=-8, angle=-90)
    return sheet.build()


def share() -> ff.FigureBuilder:
    sheet = Sheet("share", 440, 104, frame=(34, 6, 8, 18), x=axis(0, 120, DATES), y=axis(0, 100, {0: "0%", 50: "50%", 100: "100%"}),
                  y_title="Share of cases", grid="x")
    for name, (*_, color) in VARIANTS.items():
        part = [100 * cases(name, week) / total for week, total in zip(WEEKS, TOTAL, strict=True)]
        sheet.area(WEEKS, [0] * len(WEEKS), part, color, 0.14)
        sheet.line(WEEKS, part, mix((color, INK), 0.08), 1.5)
    return sheet.build()


def draw() -> ff.Document:
    return ff.plate([ff.PlateRow([stream()]), ff.PlateRow([share()])], width=468, row_gap=6, id="waves")
