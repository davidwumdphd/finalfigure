"""Two waves at right angles, at 36 pairs of speeds."""

from __future__ import annotations

import math

import finalfigure as ff

from sheet import BLUE, CRIMSON, INDIGO, ORANGE, PURPLE, TAU, TEAL, Sheet, axis, mix


def draw() -> ff.FigureBuilder:
    n = 6
    sheet = Sheet("lissajous", 300, 300, frame=(6, 6, 6, 6), x=axis(0, n, []), y=axis(0, n, []), axes="")
    for row in range(n):
        for col in range(n):
            a, b = col + 1, n - row
            paths = []
            for s in range(48):
                part = [TAU * (s + k / 8) / 48 for k in range(9)]
                paths.append(([col + 0.5 + 0.4 * math.sin(a * t + math.pi / 5) for t in part], [row + 0.5 + 0.4 * math.sin(b * t) for t in part],
                              mix((INDIGO, BLUE, TEAL, "#EAB308", ORANGE, CRIMSON, PURPLE, INDIGO), s / 47)))
            sheet.lines(paths, 1.0)
    return sheet.build()
