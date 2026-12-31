"""Ten teams changing places over eleven years (simulated)."""

from __future__ import annotations

from random import Random

import finalfigure as ff

from sheet import CRIMSON, SLATE, WHEEL, Sheet, axis


def draw() -> ff.FigureBuilder:
    names = ["Coral", "Finch", "Heron", "Lynx", "Moth", "Otter", "Pika", "Seal", "Tern", "Vole"]
    rng = Random(18)
    years = list(range(2016, 2027))
    score = {n: rng.uniform(0, 9) for n in names}
    order = []
    for _ in years:
        order.append({n: k + 1 for k, n in enumerate(sorted(names, key=lambda n: -score[n]))})
        score = {n: s + rng.gauss(0, 2.1) for n, s in score.items()}
    sheet = Sheet("ranks", 340, 255, frame=(12, 58, 10, 20), x=axis(2015.8, 2026, []), y=axis(10.6, 0.5, []), axes="")
    colors = dict(zip(names, (*WHEEL, "#CA8A04", CRIMSON), strict=True))
    last = order[-1]
    for name in sorted(names, key=lambda n: -last[n]):
        lead = last[name] <= 4
        xs, ys = [], []
        for i in range(len(years) - 1):
            a, b = order[i][name], order[i + 1][name]
            for s in range(16):
                f = s / 16
                xs.append(years[i] + f)
                ys.append(a + (b - a) * (3 * f * f - 2 * f ** 3))
        xs.append(years[-1])
        ys.append(last[name])
        color = colors[name] if lead else "#CBD5E1"
        sheet.line(xs, ys, "#FFFFFF", 7.0)
        sheet.line(xs, ys, color, 4.2 if lead else 2.6)
        sheet.points(years, [o[name] for o in order], color, 5.4 if lead else 3.6, stroke_color="#FFFFFF", stroke_width=1.4)
        sheet.text(f"{last[name]}  {name}", 2026, last[name], color if lead else SLATE, 8.5, weight=700 if lead else 400, dx=11)
    for year in years[::2]:
        sheet.text(str(year), year, 10.6, SLATE, 7.5, "center", dy=8)
    return sheet.build()
