"""Links between brain networks (simulated)."""

from __future__ import annotations

import math
from random import Random

import finalfigure as ff

from sheet import TAU, WHEEL, Sheet, axis, polar


def draw() -> ff.FigureBuilder:
    rng = Random(8)
    names = ["Visual", "Motor", "Attention", "Limbic", "Control", "Default", "Salience", "Memory"]
    sizes = [15, 13, 11, 9, 13, 16, 9, 10]
    sheet = Sheet("connectome", 300, 300, frame=(0, 0, 0, 0), x=axis(-150, 150, []), y=axis(-150, 150, []), axes="")
    gap, unit = 0.05, (TAU - 8 * 0.05) / sum(sizes)
    nodes, spans, at = [], [], 0.0
    for group, size in enumerate(sizes):
        spans.append((at, at + size * unit))
        nodes += [(group, at + (i + 0.5) * unit) for i in range(size)]
        at += size * unit + gap
    paths = []
    for group, turn in nodes:
        for _ in range(rng.choice((1, 1, 2, 3))):
            # Most links stay in the network or join it to one of two partner networks.
            target = rng.choices((group, (group + 3) % 8, (group + 5) % 8, rng.randrange(8)), (4, 5, 2, 0.6))[0]
            _, other = rng.choice([n for n in nodes if n[0] == target])
            (x0, y0), (x1, y1) = polar(108, turn), polar(108, other)
            apart = abs((turn - other + math.pi) % TAU - math.pi) / math.pi
            pull = 0.5 * (1 - apart)
            cx, cy = (x0 + x1) / 2 * pull * 1.6, (y0 + y1) / 2 * pull * 1.6
            steps = [i / 24 for i in range(25)]
            paths.append((
                [(1 - t) ** 2 * x0 + 2 * t * (1 - t) * cx + t * t * x1 for t in steps],
                [(1 - t) ** 2 * y0 + 2 * t * (1 - t) * cy + t * t * y1 for t in steps], WHEEL[group],
            ))
    rng.shuffle(paths)
    sheet.arcs([0] * 8, [0] * 8, [a for a, _ in spans], [b for _, b in spans], list(WHEEL), 121)
    sheet.points([0], [0], "#FFFFFF", 112)
    sheet.lines(paths, 0.9, opacity=0.6)
    dots = [polar(108, turn) for _, turn in nodes]
    sheet.points([x for x, _ in dots], [y for _, y in dots], [WHEEL[g] for g, _ in nodes], 1.9)
    for name, (a, b), color in zip(names, spans, WHEEL, strict=True):
        middle = (a + b) / 2
        x, y = polar(130, middle)
        tilt = math.degrees(middle) + (0 if math.cos(middle) > 0 else 180)
        sheet.text(name, x, y, color, 8.5, "center", 600, angle=(tilt + 180) % 360 - 180)
    return sheet.build()
