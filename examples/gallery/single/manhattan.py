"""A genome-wide scan (simulated)."""

from __future__ import annotations

import math
from random import Random

import finalfigure as ff

from sheet import CRIMSON, INDIGO, INK, SLATE, Sheet, axis


def draw() -> ff.FigureBuilder:
    rng = Random(77)
    lengths = [249, 242, 198, 190, 182, 171, 159, 145, 138, 134, 135, 133, 114, 107, 102, 90, 83, 80, 59, 64, 47, 51]
    peaks = {(2, 0.62): ("Gene A", 14.5), (5, 0.3): ("Gene B", 24.0), (8, 0.7): ("Gene C", 10.4), (10, 0.82): ("Gene D", 18.2), (15, 0.4): ("Gene E", 12.6), (18, 0.5): ("Gene F", 9.3)}
    total = sum(lengths) + 8 * 21
    sheet = Sheet("manhattan", 460, 230, frame=(34, 8, 12, 26), x=axis(0, total, []), y=axis(0, 26, [0, 5, 10, 15, 20, 25]),
                  y_title="Significance (−log10 P)", axes="y")
    start, xs, ys, colors, marks = 0.0, [], [], [], []
    for c, size in enumerate(lengths):
        shade = (INDIGO, "#8FB4DC")[c % 2]
        for _ in range(size * 3):
            xs.append(start + rng.random() * size)
            ys.append(min(6.6, 0.15 + rng.expovariate(1 / 0.62)))
            colors.append(shade)
        for (where, share), (gene, top) in peaks.items():
            if where == c:
                center = start + share * size
                for _ in range(110):
                    away = rng.gauss(0, 3.4)
                    xs.append(center + away)
                    ys.append(max(0.3, top * math.exp(-abs(away) / 2.9) * rng.uniform(0.35, 1)))
                    colors.append(CRIMSON if ys[-1] > 7.3 else shade)
                marks.append((gene, center, top))
        if c < 16 or c % 2:
            sheet.text(str(c + 1), start + size / 2, 0, SLATE, 7, "center", dy=8)
        start += size + 8
    sheet.points(xs, ys, colors, 1.15, opacity=0.8)
    sheet.across([0], [total], [7.3], CRIMSON, 0.6, dash=(3.0, 2.0))
    for gene, x, y in marks:
        sheet.points([x], [y], CRIMSON, 3.0, stroke_color="#FFFFFF", stroke_width=0.8)
        sheet.text(gene, x, y, INK, 8, "center", 600, dy=-9)
    sheet.text("Chromosome", total / 2, 0, INK, 8, "center", dy=20)
    return sheet.build()
