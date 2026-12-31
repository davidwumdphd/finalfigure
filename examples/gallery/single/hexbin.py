"""Two proteins measured in about 18,000 cells (simulated)."""

from __future__ import annotations

import math
from collections import Counter
from random import Random

import finalfigure as ff

from sheet import TAU, TEAL, Sheet, axis, mix


def draw() -> ff.FigureBuilder:
    rng = Random(3)
    sheet = Sheet("hexbin", 300, 300, frame=(30, 10, 10, 30), x=axis(-0.2, 12.4, [0, 2, 4, 6, 8, 10]), y=axis(-0.2, 12.4, [0, 2, 4, 6, 8, 10]),
                  x_title="Protein A (log intensity)", y_title="Protein B (log intensity)")
    cells = [(rng.gauss(3, 0.95), rng.gauss(3.1, 0.9)) for _ in range(9000)]
    for _ in range(7000):
        a, b = rng.gauss(0, 1), rng.gauss(0, 1)
        cells.append((7.4 + 1.0 * a, 7.0 + 0.75 * a + 0.75 * b))
    cells += [(rng.gauss(7.6, 0.7), rng.gauss(2.5, 0.6)) for _ in range(2600)]
    cells = [(x, y) for x, y in cells if 0 < x < 10.4 and 0 < y < 10.4]
    size = 0.165
    w, h = size * math.sqrt(3), size * 1.5
    bins: Counter[tuple[int, int]] = Counter()
    for x, y in cells:
        best = min(((round(x / w - 0.5 * (j % 2)), j) for j in (math.floor(y / h), math.floor(y / h) + 1)),
                   key=lambda c: math.hypot((c[0] + 0.5 * (c[1] % 2)) * w - x, c[1] * h - y))
        bins[best] += 1
    top = math.sqrt(max(bins.values()))
    per = 260 / 12.6
    corners = [(math.sin(TAU * i / 6), math.cos(TAU * i / 6)) for i in range(6)]
    shape = "M" + " L".join(f"{x:.4f},{y:.4f}" for x, y in corners) + " Z"
    spots = sorted(bins.items())
    colors = [mix(("#E6F4F1", "#8FD3C1", "#2FA39B", "#1B6E8C", "#1E3A6E", "#1E1B4B"), round(math.sqrt(v) / top, 2)) for _, v in spots]
    sheet.points([(i + 0.5 * (j % 2)) * w for (i, j), _ in spots], [j * h for (_, j), _ in spots], colors, size * per * 1.03, shape=shape)
    edges = [0.2 * i for i in range(53)]
    for side in (0, 1):
        counts = Counter(int(c[side] / 0.2) for c in cells)
        tall = max(counts.values())
        lows = [edges[i] + 0.02 for i in range(52)]
        highs = [edges[i] + 0.18 for i in range(52)]
        size_ = [10.75 + 1.5 * counts[i] / tall for i in range(52)]
        box = (lows, highs, [10.75] * 52, size_) if side == 0 else ([10.75] * 52, size_, lows, highs)
        sheet.rects(*box, TEAL)
    return sheet.build()
