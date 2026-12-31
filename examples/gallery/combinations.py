"""Invented cancer drugs: how many tumor cells each one kills, and which combinations work best."""

from __future__ import annotations

import finalfigure as ff

from sheet import BLUE, CRIMSON, GREEN, INK, MUTED, ORANGE, PURPLE, SLATE, TEAL, Sheet, axis, mix

TARGETS = {"Kinase": BLUE, "Cell cycle": TEAL, "DNA repair": GREEN, "Microtubule": ORANGE, "Hormone": PURPLE}
# Mean share of tumor cells killed, and the share in the most resistant cell line.
DRUGS = [
    ("Kinase 1", 78.5, 61.0), ("Cell cycle 1", 74.2, 66.5), ("DNA repair 1", 71.0, 48.3), ("Microtubule 1", 69.6, 57.2),
    ("Kinase 2", 63.8, 39.5), ("Hormone 1", 60.3, 31.0), ("Cell cycle 2", 54.9, 44.1), ("Microtubule 2", 49.7, 36.8),
    ("DNA repair 2", 42.5, 22.6), ("Hormone 2", 36.1, 15.4),
]
STANDARD = 57.0
# Drugs (by place in NAMES), gain over the best one alone, half of its 95% interval.
NAMES = ["Kinase 1", "Cell cycle 1", "DNA repair 1", "Microtubule 1", "Hormone 1"]
COMBINATIONS = [
    ((0, 2), 11.2, 2.6), ((0, 1, 2), 9.4, 2.9), ((1, 2), 7.1, 2.4), ((0, 3), 4.6, 2.2), ((2, 3, 4), 3.0, 3.3),
    ((0, 4), 1.8, 2.5), ((3, 4), 0.4, 2.8), ((1, 2, 4), -0.7, 2.4), ((1, 3), -2.9, 2.1), ((1, 3, 4), -4.8, 2.6),
]
DIAMOND = "M0,-1 L1,0 L0,1 L-1,0 Z"


def color(name: str) -> str:
    return TARGETS[name.rsplit(" ", 1)[0]]


def signed(value: float, digits: int) -> str:
    return f"{value:+.{digits}f}".replace("-", "−") if value else "0"


def verdict(gain: float, half: float) -> str:
    """Blue for a clear gain, red for a clear loss, gray when the interval includes zero."""
    if gain > half:
        return BLUE
    if gain < -half:
        return CRIMSON
    return MUTED


def alone() -> ff.FigureBuilder:
    n = len(DRUGS)
    sheet = Sheet("alone", 228, 246, frame=(68, 26, 18, 28), x=axis(10, 90, {t: f"{t}%" for t in (10, 30, 50, 70, 90)}),
                  y=axis(-0.6, n - 0.4, []), x_title="Tumor cells killed", axes="x")
    ys = [n - 1 - i for i in range(n)]
    means, lowest, colors = [m for _, m, _ in DRUGS], [w for *_, w in DRUGS], [color(name) for name, *_ in DRUGS]
    sheet.across([10] * n, [90] * n, ys, "#F1F5F9", 5.0)
    sheet.rects([STANDARD - 3], [STANDARD + 3], [-0.6], [n - 0.4], CRIMSON, fill_opacity=0.12)
    sheet.up([STANDARD], [-0.6], [n - 0.4], CRIMSON, 0.75, dash=(3.0, 2.0))
    sheet.across(lowest, means, ys, colors, 2.0, opacity=0.45)
    sheet.points(lowest, ys, colors, 3.0, shape=DIAMOND, stroke_color=INK, stroke_width=0.6)
    sheet.points(means, ys, colors, 4.0, stroke_color=INK, stroke_width=0.75)
    for (name, mean, _), y in zip(DRUGS, ys, strict=True):
        sheet.text(name, 10, y, INK, 7, "right", dx=-6)
        sheet.text(f"{mean:.1f}", 90, y, INK, 7, "right", 600, dx=22)
    sheet.text("Standard drug", STANDARD, n - 0.4, CRIMSON, 7, "center", 600, dy=-7)
    sheet.text("Mean", means[-2], 1, SLATE, 6, "center", dy=-9)
    sheet.text("Lowest", lowest[-2], 1, SLATE, 6, "center", dy=-9)
    return sheet.build()


def together() -> ff.FigureBuilder:
    n = len(COMBINATIONS)
    column = [-20.4 + 2.7 * k for k in range(len(NAMES))]
    sheet = Sheet("together", 212, 246, frame=(4, 28, 64, 28), x=axis(-21.8, 14.2, []), y=axis(-0.6, n - 0.4, []), axes="")
    ys = [n - 1 - i for i in range(n)]
    striped = ys[1::2]
    sheet.rects([-21.8] * len(striped), [14.2] * len(striped), [y - 0.5 for y in striped], [y + 0.5 for y in striped], "#F8FAFC")
    sheet.points(column * n, [y for y in ys for _ in column], "#DCE3EC", 2.6)
    sheet.across([column[members[0]] for members, *_ in COMBINATIONS], [column[members[-1]] for members, *_ in COMBINATIONS], ys, INK, 1.2)
    on = [(k, y) for (members, *_), y in zip(COMBINATIONS, ys, strict=True) for k in members]
    sheet.points([column[k] for k, _ in on], [y for _, y in on], [color(NAMES[k]) for k, _ in on], 3.7, stroke_color=INK, stroke_width=0.75)
    sheet.up([0], [-0.6], [n - 0.4], INK, 0.75)
    tone = [verdict(gain, half) for _, gain, half in COMBINATIONS]
    sheet.across([g - h for _, g, h in COMBINATIONS], [g + h for _, g, h in COMBINATIONS], ys, tone, 1.5)
    sheet.points([g for _, g, _ in COMBINATIONS], ys, tone, 3.4, stroke_color=INK, stroke_width=0.75)
    for (_, gain, _), y in zip(COMBINATIONS, ys, strict=True):
        sheet.text(signed(gain, 1), 14.2, y, INK, 7, "right", 600, dx=23)
    for k, name in enumerate(NAMES):
        sheet.text(name, column[k], n - 0.4, mix((color(name), INK), 0.3), 6.5, weight=600, dx=1, dy=-3, angle=-58)
    # The axis covers the gains only, not the columns of dots.
    sheet.draw_axis("x", axis(-7.9, 14.2, {t: signed(t, 0) for t in (-5, 0, 5, 10)}), "Gain over best single drug (points)")
    return sheet.build()


def draw() -> ff.Document:
    return ff.plate([ff.PlateRow([alone(), together()], gap=0)], width=468, id="combinations")
