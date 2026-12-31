"""One night of sleep: stages above, brain waves below (simulated)."""

from __future__ import annotations

import math
from random import Random

import finalfigure as ff

from sheet import EMBER, INK, LINE, Sheet, axis, bump, mix


def draw() -> ff.FigureBuilder:
    rng = Random(90)
    wide, tall = 150, 46
    stages = []
    for t in range(wide):
        hour = 8 * t / wide
        cycle = (hour % 1.55) / 1.55
        deep = 1 - hour / 9
        stages.append(4 if hour < 0.22 or 5.02 < hour < 5.14 else 3 if cycle > 1 - 0.13 - 0.03 * hour else 0 if 0.22 < cycle < 0.22 + 0.55 * deep ** 1.6 else 1 if cycle < 0.1 else 2 - (cycle < 0.22))
    ticks = {i * wide / 8: str(i) for i in range(0, 9, 2)}
    sheet = Sheet("sleep", 340, 255, frame=(42, 8, 8, 30), x=axis(0, wide, ticks), y=axis(0, 74, []), x_title="Hours asleep", axes="x")
    rows = []
    for t in range(wide):
        s = stages[t]
        for f in range(tall):
            hz = 25 * (f + 0.5) / tall
            level = 0.62 * math.exp(-hz / 5) + 0.10
            level += {0: 0.75 * bump(hz, 1.4, 2.6), 1: 0.22 * bump(hz, 5.5, 2.4), 2: 0.42 * bump(hz, 13.2, 1.5) + 0.2 * bump(hz, 2, 2), 3: 0.24 * bump(hz, 6.5, 2) - 0.08, 4: 0.5 * bump(hz, 10, 1.4) + 0.12}[s]
            rows.append((t, f, level + rng.gauss(0, 0.05)))
    palette = [mix(EMBER, k / 28) for k in range(29)]
    sheet.rects([t for t, _, _ in rows], [min(wide, t + 1.08) for t, _, _ in rows], [f for _, f, _ in rows], [f + 1.08 for _, f, _ in rows],
                [palette[min(28, max(0, int(v * 27)))] for *_, v in rows])
    sheet.across([0] * 5, [wide] * 5, [51, 56, 61, 66, 71], LINE, 0.5)
    height = {4: 71, 3: 66, 1: 61, 2: 56, 0: 51}
    path = [(x, height[s]) for t, s in enumerate(stages) for x in (t, t + 1)]
    sheet.line([x for x, _ in path], [y for _, y in path], INK, 1.1)
    for s, name in ((71, "Awake"), (66, "REM"), (61, "N1"), (56, "N2"), (51, "N3")):
        sheet.text(name, 0, s, INK, 7, "right", dx=-5)
    for hz in (5, 10, 15, 20):
        sheet.text(f"{hz} Hz", 0, hz * tall / 25, INK, 7, "right", dx=-5)
    return sheet.build()
