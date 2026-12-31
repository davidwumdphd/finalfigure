"""Simulated reaction times as rainclouds, and sleep against memory with its marginal densities."""

from __future__ import annotations

import math
from random import Random
from statistics import fmean, quantiles

import finalfigure as ff

from sheet import AXIS, BLUE, CRIMSON, GREEN, INK, LINE, MUTED, ORANGE, Sheet, axis, mix


def density(values: list[float], at: list[float], width: float) -> list[float]:
    """Gaussian kernel density of ``values`` at each point of ``at``."""
    area = len(values) * width * math.sqrt(2 * math.pi)
    return [sum(math.exp(-0.5 * ((x - v) / width) ** 2) for v in values) / area for x in at]


def tint(hours: float) -> str:
    return mix((ORANGE, BLUE), (hours - 4) / 5)


def rainclouds() -> ff.FigureBuilder:
    rng = Random(12)
    groups = {
        "Rested": (BLUE, [rng.gauss(262, 21) for _ in range(90)]),
        "Caffeine": (GREEN, [rng.gauss(249, 18) for _ in range(90)]),
        "One night awake": (ORANGE, [rng.gauss(306, 31) + max(0, rng.gauss(0, 14)) for _ in range(90)]),
        "Two nights awake": (CRIMSON, [rng.gauss(338, 22) if rng.random() < 0.55 else rng.gauss(418, 20) for _ in range(90)]),
    }
    ticks = [200, 250, 300, 350, 400, 450]
    sheet = Sheet("rainclouds", 252, 236, frame=(54, 6, 8, 28), x=axis(190, 492, ticks), y=axis(-0.48, 3.85, []),
                  x_title="Reaction time (ms)", axes="x")
    at = [190 + 1.5 * i for i in range(202)]
    sheet.up(ticks, [-0.48] * len(ticks), [3.85] * len(ticks), "#EEF2F7", 0.5)
    for i, (name, (color, values)) in enumerate(groups.items()):
        base = 3 - i
        curve = [base + 0.1 + 25 * d for d in density(values, at, 8.5)]
        sheet.area(at, [base + 0.1] * len(at), curve, color, 0.75)
        sheet.line(at, curve, mix((color, INK), 0.2), 0.9)
        sheet.points(values, [base - 0.23 + rng.uniform(-0.105, 0.105) for _ in values], color, 1.35, opacity=0.55)
        q1, mid, q3 = quantiles(values, n=4)
        reach = 1.5 * (q3 - q1)
        low, high = min(v for v in values if v >= q1 - reach), max(v for v in values if v <= q3 + reach)
        sheet.across([low], [high], [base], INK, 0.75)
        sheet.rects([q1], [q3], [base - 0.055], [base + 0.055], "#FFFFFF")
        sheet.across([q1, q1], [q3, q3], [base - 0.055, base + 0.055], INK, 0.75)
        sheet.up([q1, q3], [base - 0.055] * 2, [base + 0.055] * 2, INK, 0.75)
        sheet.up([mid], [base - 0.055], [base + 0.055], color, 2.0)
        *first, last = name.split()
        if first:
            sheet.text(" ".join(first), 190, base, INK, 7, "right", 600, dx=-6, dy=-4)
        sheet.text(last, 190, base, INK, 7, "right", 600, dx=-6, dy=5 if first else 0)
    return sheet.build()


def paired() -> ff.FigureBuilder:
    rng = Random(33)
    n = 150
    sleep = [min(9.4, max(3.2, rng.gauss(6.6, 1.25))) for _ in range(n)]
    score = [31 + 8.1 * s - 0.22 * (s - 6) ** 2 + rng.gauss(0, 6.4) for s in sleep]
    mx, my = fmean(sleep), fmean(score)
    sxx = sum((s - mx) ** 2 for s in sleep)
    sxy = sum((a - mx) * (b - my) for a, b in zip(sleep, score, strict=True))
    syy = sum((b - my) ** 2 for b in score)
    slope = sxy / sxx
    error = math.sqrt(sum((b - my - slope * (a - mx)) ** 2 for a, b in zip(sleep, score, strict=True)) / (n - 2))
    # The points fill 3 to 9.6 by 45 to 115. The two densities sit above and to the right of them.
    sheet = Sheet("paired", 188, 236, frame=(30, 6, 8, 28), x=axis(3, 10.8, []), y=axis(45, 127, []), axes="")
    fit = [3.1 + 0.1 * i for i in range(65)]
    middle = [my + slope * (x - mx) for x in fit]
    # 1.976 is the 97.5th percentile of t with 148 degrees of freedom.
    half = [1.976 * error * math.sqrt(1 / n + (x - mx) ** 2 / sxx) for x in fit]
    sheet.across([3] * 3, [9.6] * 3, [60, 80, 100], LINE, 0.375)
    sheet.points(sleep, score, [tint(s) for s in sleep], 2.4, stroke_color="#FFFFFF", stroke_width=0.5)
    sheet.area(fit, [m - h for m, h in zip(middle, half, strict=True)], [m + h for m, h in zip(middle, half, strict=True)], INK, 0.16)
    sheet.line(fit, middle, INK, 1.4)
    xs, ys = [3 + 0.066 * i for i in range(101)], [45 + 0.7 * i for i in range(101)]
    above, right = [117 + 29 * d for d in density(sleep, xs, 0.42)], density(score, ys, 3.6)
    sheet.shade(xs, [117.0] * 101, above, [tint(x) for x in xs])
    # An area runs along x, so the density on the right is drawn as thin bars.
    sheet.rects([9.8] * 100, [9.8 + 31 * (right[k] + right[k + 1]) / 2 for k in range(100)], ys[:-1], [y + 1.2 for y in ys[:-1]], MUTED)
    # Both axes stop where the densities begin.
    x_unit, y_unit = 7.8 / 152, 82 / 200  # One point, in data units.
    sheet.across([3], [9.6], [45], AXIS, 0.75)
    sheet.up([3], [45], [115], AXIS, 0.75)
    for tick in (4, 6, 8):
        sheet.up([tick], [45 - 3 * y_unit], [45], AXIS, 0.75)
        sheet.text(str(tick), tick, 45, align="center", dy=8.5)
    for tick in (60, 80, 100):
        sheet.across([3 - 3 * x_unit], [3], [tick], AXIS, 0.75)
        sheet.text(str(tick), 3, tick, align="right", dx=-5.25)
    sheet.text("Hours of sleep", 6.3, 45, size=8, align="center", dy=21)
    sheet.text("Memory score", 3, 80, size=8, align="center", dx=-23, angle=-90)
    sheet.text(f"r = {sxy / math.sqrt(sxx * syy):.2f}", 3.25, 111, INK, 7, weight=600)
    return sheet.build()


def draw() -> ff.Document:
    return ff.plate([ff.PlateRow([rainclouds(), paired()], gap=0)], width=468, id="distributions")
