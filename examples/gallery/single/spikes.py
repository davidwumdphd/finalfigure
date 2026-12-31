"""64 brain cells firing in turn (simulated)."""

from __future__ import annotations

from random import Random

import finalfigure as ff

from sheet import BLUE, CRIMSON, GREEN, INDIGO, INK, ORANGE, SLATE, TEAL, Sheet, axis, bump, mix


def draw() -> ff.FigureBuilder:
    rng = Random(33)
    cells, end = 64, 8.0
    ticks = [0, 2, 4, 6, 8]
    sheet = Sheet("spikes", 340, 255, frame=(26, 8, 8, 30), x=axis(0, end, ticks), y=axis(-22, 65, []), x_title="Time (s)", axes="x")
    xs, lows, highs, colors, rate = [], [], [], [], [0.0] * 161
    for cell in range(cells):
        place = cell / cells
        t = 0.0
        while t < end:
            t += rng.expovariate(48)
            lap = (t % 2.0) / 2.0
            away = min(abs(lap - place), 1 - abs(lap - place))
            if t < end and rng.random() < 0.028 + 0.92 * bump(away, 0, 0.055):
                xs.append(t)
                lows.append(cell + 0.08)
                highs.append(cell + 0.92)
                colors.append(mix((INDIGO, BLUE, TEAL, GREEN, "#EAB308", ORANGE, CRIMSON), place))
                rate[min(160, int(t * 20))] += 1
    sheet.up(xs, lows, highs, colors, 0.75)
    smooth = [sum(rate[max(0, i - 3):i + 4]) / len(rate[max(0, i - 3):i + 4]) for i in range(161)]
    top = max(smooth)
    line = [-20 + 16 * v / top for v in smooth]
    at = [i / 20 for i in range(161)]
    sheet.area(at, [-20] * 161, line, "#CBD5E1")
    sheet.line(at, line, SLATE, 1.0)
    sheet.text("64 cells", 0, 32, INK, 8, "center", dx=-12, angle=-90)
    sheet.text("Rate", 0, -12, INK, 8, "center", dx=-12, angle=-90)
    return sheet.build()
