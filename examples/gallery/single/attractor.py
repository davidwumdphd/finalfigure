"""Where a Clifford map lands over 1.5 million steps. Brighter means more often."""

from __future__ import annotations

import math
from collections import Counter

import finalfigure as ff

from sheet import EMBER, NIGHT, Sheet, axis, mix


def draw() -> ff.FigureBuilder:
    a, b, c, d, wide, high = -1.4, 1.6, 1.0, 0.7, 320, 240
    x = y = 0.1
    hits: Counter[tuple[int, int]] = Counter()
    for _ in range(1_500_000):
        x, y = math.sin(a * y) + c * math.cos(a * x), math.sin(b * x) + d * math.cos(b * y)
        hits[int((x + 2.2) / 4.4 * wide), int((y + 1.95) / 3.9 * high)] += 1
    top = math.log(max(hits.values()))
    # Join neighbors of one shade into a single strip.
    strips: list[list[int]] = []
    for (row, col), count in sorted(((j, i), v) for (i, j), v in hits.items()):
        shade = min(27, int(28 * math.log(count + 1) / top))
        if strips and strips[-1][0] == row and strips[-1][2] == col and strips[-1][3] == shade:
            strips[-1][2] = col + 1
        else:
            strips.append([row, col, col + 1, shade])
    sheet = Sheet("attractor", 340, 255, frame=(0, 0, 0, 0), x=axis(0, wide, []), y=axis(0, high, []), axes="")
    sheet.background(NIGHT)
    shades = [mix(EMBER, 0.05 + k / 28) for k in range(28)]
    sheet.rects([s[1] for s in strips], [s[2] + 0.08 for s in strips], [s[0] for s in strips], [s[0] + 1.08 for s in strips],
                [shades[s[3]] for s in strips])
    return sheet.build()
