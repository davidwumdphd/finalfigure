"""Pulses from a spinning star, one line per turn (simulated)."""

from __future__ import annotations

import math
from random import Random

import finalfigure as ff

from sheet import Sheet, axis, bump


def draw() -> ff.FigureBuilder:
    rng = Random(1919)
    sheet = Sheet("pulsar", 300, 300, frame=(0, 0, 0, 0), x=axis(-0.35, 1.35, []), y=axis(-7, 70, []), axes="")
    sheet.background("#050505")
    xs = [i / 180 for i in range(181)]
    for row in range(52):
        base = 52 - row
        peaks = [(rng.gauss(0.5, 0.075), rng.uniform(0.014, 0.05), rng.uniform(1.5, 9.5)) for _ in range(6)]
        noise = [rng.random() for _ in range(40)]
        ys = []
        for x in xs:
            at = x * 38
            i = int(at)
            f = (1 - math.cos(math.pi * (at - i))) / 2
            hum = noise[i] * (1 - f) + noise[i + 1] * f
            ys.append(base + sum(h * bump(x, c, w) for c, w, h in peaks) * 0.72 + hum * (0.35 + 1.5 * bump(x, 0.5, 0.2)))
        sheet.area(xs, [base - 1.2] * len(xs), ys, "#050505")
        sheet.line(xs, ys, "#F8FAFC", 0.85)
    return sheet.build()
