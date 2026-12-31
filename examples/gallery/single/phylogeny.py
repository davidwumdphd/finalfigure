"""A family tree of 132 bacterial strains, with two measurements around it (simulated)."""

from __future__ import annotations

import math
from random import Random

import finalfigure as ff

from sheet import INK, TAU, WHEEL, Sheet, axis, mix, polar


def draw() -> ff.FigureBuilder:
    rng = Random(12)
    tips, paths = 132, []
    sheet = Sheet("phylogeny", 300, 300, frame=(0, 0, 0, 0), x=axis(-150, 150, []), y=axis(-150, 150, []), axes="")
    turn = [0.12 + (TAU - 0.24) * (i + 0.5) / tips for i in range(tips)]
    clades = [0, 17, 41, 58, 83, 101, 118, tips]
    clade = [next(k for k in range(7) if clades[k] <= i < clades[k + 1]) for i in range(tips)]

    def grow(low: int, high: int, start: float) -> float:
        """Draw the branches above tips ``low`` to ``high``; return the angle of their shared branch."""
        inside = [c for c in clades if low < c < high]
        shade = INK if inside else WHEEL[clade[low]]
        if high - low == 1:
            paths.append(([polar(r, turn[low])[0] for r in (start, 104)], [polar(r, turn[low])[1] for r in (start, 104)], shade))
            return turn[low]
        cut = min(inside, key=lambda c: abs(c - (low + high) / 2)) if inside else rng.randint(low + math.ceil((high - low) * 0.25), high - math.ceil((high - low) * 0.25))
        room = 104 - start
        node = start + (rng.uniform(5, 13) if inside else room * rng.uniform(0.1, 0.36))
        a, b = grow(low, cut, node), grow(cut, high, node)
        steps = [a + (b - a) * i / 24 for i in range(25)]
        paths.append(([polar(node, s)[0] for s in steps], [polar(node, s)[1] for s in steps], shade))
        middle = (a + b) / 2
        paths.append(([polar(r, middle)[0] for r in (start, node)], [polar(r, middle)[1] for r in (start, node)], shade))
        return middle

    half = (TAU - 0.24) / tips / 2
    drug = [min(1.0, max(0.0, 0.18 + 0.75 * (clade[i] in (1, 4)) + rng.gauss(0, 0.16))) for i in range(tips)]
    for radius, shades in (
        (142, [mix(("#FFF7ED", "#FDBA74", "#C2410C"), d) for d in drug]), (131, "#FFFFFF"),
        (129, [mix(("#EFF6FF", "#7FB1DD", "#1E3A8A"), rng.random() * 0.45 + 0.5 * (clade[i] % 2)) for i in range(tips)]), (118, "#FFFFFF"),
        (116, [WHEEL[c] for c in clade]), (109, "#FFFFFF"),
    ):
        if isinstance(shades, str):
            sheet.points([0], [0], shades, radius)
        else:
            sheet.arcs([0] * tips, [0] * tips, [t - half for t in turn], [t + half * 1.02 for t in turn], shades, radius)
    grow(0, tips, 6)
    sheet.lines(paths, 0.8)
    return sheet.build()
