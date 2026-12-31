"""Two pictures of chaos: the Lorenz attractor and the logistic map."""

from __future__ import annotations

import math

import finalfigure as ff

from sheet import Sheet, axis, mix

FLARE = ("#0F172A", "#312E81", "#6D28D9", "#C026D3", "#F43F5E", "#FB923C", "#FDE047")


def attractor() -> ff.FigureBuilder:
    def push(x: float, y: float, z: float) -> tuple[float, float, float]:
        return 10 * (y - x), x * (28 - z) - y, x * y - 8 / 3 * z

    def ahead(at: tuple, by: tuple, h: float) -> tuple:
        return tuple(p + h * q for p, q in zip(at, by, strict=True))

    at, h, path = (0.6, 1.1, 14.0), 0.006, []
    for step in range(11000):
        a = push(*at)
        b = push(*ahead(at, a, h / 2))
        c = push(*ahead(at, b, h / 2))
        d = push(*ahead(at, c, h))
        at = tuple(p + h / 6 * (i + 2 * j + 2 * k + m) for p, i, j, k, m in zip(at, a, b, c, d, strict=True))
        if step > 400:
            x, y, z = at
            path.append((0.92 * x - 0.12 * y, z, math.hypot(*push(*at))))
    # Slow stretches first, so the fast, bright ones end up on top.
    parts = sorted((path[i:i + 6] for i in range(0, len(path) - 1, 5)), key=lambda part: part[0][2])
    sheet = Sheet("attractor", 262, 232, frame=(4, 4, 6, 6), x=axis(-17, 17, []), y=axis(0, 49, []), axes="")
    sheet.lines([
        ([p[0] for p in part], [p[1] for p in part], mix(FLARE, round(24 * min(1.0, (part[0][2] / 300) ** 0.7)) / 24)) for part in parts
    ], 0.45, opacity=0.8)
    return sheet.build()


def cascade() -> ff.FigureBuilder:
    sheet = Sheet("cascade", 178, 232, frame=(30, 8, 6, 28), x=axis(2.8, 4.0, [2.8, 3.2, 3.6, 4.0]), y=axis(0, 1, [0, 0.5, 1]),
                  x_title="Growth rate", y_title="Population")
    xs, ys, shade = [], [], []
    columns = 420
    for i in range(columns):
        rate = 2.8 + 1.2 * (i + 0.5) / columns
        value = 0.5
        for _ in range(500):
            value = rate * value * (1 - value)
        seen = set()
        for _ in range(46):
            value = rate * value * (1 - value)
            if round(value * 700) not in seen:
                seen.add(round(value * 700))
                xs.append(rate)
                ys.append(value)
                shade.append(mix(FLARE, round(18 * (0.12 + 0.72 * i / columns)) / 18))
    sheet.points(xs, ys, shade, 0.36, opacity=0.75)
    return sheet.build()


def draw() -> ff.Document:
    return ff.plate([ff.PlateRow([attractor(), cascade()], gap=0)], width=468, id="chaos")
