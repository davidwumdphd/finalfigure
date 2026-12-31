"""Gut bacteria by phylum, class and species (simulated)."""

from __future__ import annotations


import finalfigure as ff

from sheet import BLUE, CRIMSON, GREEN, INK, ORANGE, PURPLE, SLATE, TAU, Sheet, axis, mix, polar


def draw() -> ff.FigureBuilder:
    tree = {
        "Firmicutes": (BLUE, {"Clostridia": [9, 7, 5, 4, 3], "Bacilli": [5, 3, 2], "Negativicutes": [3, 2]}),
        "Bacteroidota": (GREEN, {"Bacteroidia": [11, 7, 4, 3], "Flavobacteria": [3, 2]}),
        "Actinomycetota": (ORANGE, {"Bifidobacteria": [6, 3], "Coriobacteria": [2, 2]}),
        "Pseudomonadota": (CRIMSON, {"Gamma": [4, 2, 1], "Beta": [2, 1]}),
        "Verrucomicrobiota": (PURPLE, {"Akkermansia": [4]}),
    }
    sheet = Sheet("sunburst", 300, 300, frame=(0, 0, 0, 0), x=axis(-150, 150, []), y=axis(-150, 150, []), axes="")
    total = sum(sum(sum(v) for v in kids.values()) for _, kids in tree.values())
    rings: dict[int, list[tuple[float, float, str]]] = {0: [], 1: [], 2: []}
    labels, at = [], 0.0
    for name, (color, kids) in tree.items():
        begin = at
        for j, (_, leaves) in enumerate(kids.items()):
            first = at
            for k, leaf in enumerate(leaves):
                step = TAU * leaf / total
                rings[2].append((at, at + step, mix((color, "#FFFFFF"), 0.42 + 0.09 * k)))
                at += step
            rings[1].append((first, at, mix((color, "#FFFFFF"), 0.16 + 0.14 * j)))
        rings[0].append((begin, at, color))
        labels.append((name, (begin + at) / 2, (at - begin) / TAU))
    for ring, radius in ((2, 143), (1, 114), (0, 84)):
        part = rings[ring]
        sheet.arcs([0] * len(part), [0] * len(part), [a for a, _, _ in part], [b for _, b, _ in part], [c for *_, c in part], radius,
                   stroke_color="#FFFFFF", stroke_width=1.2)
    sheet.points([0], [0], "#FFFFFF", 44)
    for name, middle, share in labels:
        if share > 0.09:
            x, y = polar(64, middle)
            sheet.text(f"{share:.0%}", x, y, "#FFFFFF", 10, "center", 700)
    sheet.text("Gut", 0, 0, INK, 13, "center", 700, dy=-7)
    sheet.text("bacteria", 0, 0, SLATE, 9, "center", dy=8)
    return sheet.build()
