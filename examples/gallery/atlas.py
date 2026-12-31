"""A simulated cell atlas: an embedding of 5,200 cells and the genes that mark each type."""

from __future__ import annotations

import math
from random import Random

import finalfigure as ff

from sheet import BLUE, CRIMSON, GREEN, INDIGO, INK, LINE, ORANGE, PINK, PURPLE, SLATE, Sheet, axis, mix

# Name: center, spread along and across, tilt, share of cells, color.
CELLS = {
    "Naive T": ((-6.4, 3.4), (1.55, 0.72), 0.5, 0.16, BLUE),
    "Memory T": ((-4.0, 0.9), (1.35, 0.7), -0.7, 0.14, "#6FA0DC"),
    "Cytotoxic T": ((-6.9, -2.1), (1.25, 0.75), 1.1, 0.12, INDIGO),
    "Natural killer": ((-3.3, -4.3), (1.0, 0.68), 0.2, 0.08, PURPLE),
    "B": ((0.4, 5.1), (1.35, 0.72), -0.15, 0.13, GREEN),
    "Plasma": ((3.9, 6.0), (0.62, 0.44), 0.3, 0.04, "#80BA5A"),
    "Monocyte": ((4.7, -0.6), (1.65, 0.9), 0.95, 0.17, ORANGE),
    "Dendritic": ((2.0, -3.4), (0.75, 0.5), -0.5, 0.06, "#F2B701"),
    "Neutrophil": ((6.9, -4.5), (1.15, 0.7), 0.6, 0.07, CRIMSON),
    "Platelet": ((7.9, 3.3), (0.5, 0.4), 0.0, 0.03, PINK),
}


def embedding() -> ff.FigureBuilder:
    rng = Random(3)
    sheet = Sheet("embedding", 262, 268, frame=(6, 6, 6, 14), x=axis(-10, 10, []), y=axis(-7.6, 8.1, []), axes="")
    dots = []
    for name, ((x, y), (length, width), tilt, share, color) in CELLS.items():
        for _ in range(round(5200 * share)):
            along, across = (max(-2.3, min(2.3, rng.gauss(0, 1))) * rng.uniform(0.9, 1.05) for _ in range(2))
            across += 0.28 * (along * along - 1)
            u, v = along * length * 0.78, across * width * 0.78
            shade = mix((color, "#FFFFFF"), rng.uniform(0, 0.38))
            dots.append((x + u * math.cos(tilt) - v * math.sin(tilt), y + u * math.sin(tilt) + v * math.cos(tilt), shade))
    rng.shuffle(dots)
    dots = [dot for dot in dots if -9.8 < dot[0] < 9.8 and -7.4 < dot[1] < 7.9]
    sheet.points(*zip(*dots, strict=True), r=1.05)
    place = {
        "Naive T": (-6.6, 6.1), "Memory T": (-1.55, 2.2), "Cytotoxic T": (-8.6, 0.72), "Natural killer": (-3.4, -6.5),
        "B": (0.2, 7.2), "Plasma": (4.2, 7.55), "Monocyte": (8.35, 0.4), "Dendritic": (1.5, -5.0),
        "Neutrophil": (6.6, -6.7), "Platelet": (7.9, 4.75),
    }
    for name, (x, y) in place.items():
        sheet.text(name, x, y, mix((CELLS[name][-1], INK), 0.25), 7, "center", 600)
    sheet.across([-9.7], [-7.3], [-7.3], INK, 0.75)
    sheet.up([-9.7], [-7.3], [-5.2], INK, 0.75)
    sheet.text("UMAP 1", -9.7, -7.3, SLATE, 6, dy=7)
    sheet.text("UMAP 2", -9.7, -7.3, SLATE, 6, dx=-0.5, dy=-38)
    return sheet.build()


def dot_size(share: float) -> float:
    return 1.0 + 4.6 * math.sqrt(share)


def tint(color: str, level: float) -> str:
    """Pale for low expression, full color for high."""
    return mix((mix(("#FFFFFF", color), 0.22), color, mix((color, INK), 0.18)), level)


def markers() -> ff.FigureBuilder:
    rng = Random(8)
    genes = ["TCF1", "IL7R", "CD8A", "GNLY", "MS4A1", "JCHAIN", "LYZ", "FCER1A", "S100A8", "PPBP"]
    n = len(genes)
    colors = [cell[-1] for cell in CELLS.values()]
    sheet = Sheet("markers", 178, 268, frame=(56, 4, 34, 6), x=axis(-0.6, 9.8, []), y=axis(12.4, -0.6, []), axes="")
    sheet.across([-0.6] * n, [9.6] * n, range(n), LINE, 0.375)
    # Genes shared between related cell types, by row and column.
    near = {
        (0, 1): 0.62, (1, 0): 0.45, (2, 1): 0.4, (2, 3): 0.42, (3, 2): 0.38, (4, 5): 0.12,
        (5, 4): 0.35, (6, 7): 0.25, (6, 8): 0.5, (7, 6): 0.6, (8, 6): 0.55,
    }
    for i, name in enumerate(CELLS):
        for j in range(n):
            level = 0.92 + rng.uniform(-0.08, 0.08) if i == j else near.get((i, j), rng.uniform(0.02, 0.13))
            sheet.points([j], [i], tint(colors[i], level), dot_size(level))
        sheet.text(name, -0.6, i, mix((colors[i], INK), 0.25), 7, "right", 600, dx=-4)
    for j, gene in enumerate(genes):
        sheet.text(gene, j, -0.6, mix((colors[j], INK), 0.25), 6.5, weight=600, dx=1.5, dy=-3, angle=-55)
    for k, share in enumerate((0.1, 0.5, 1.0)):
        at = 0.1 + k * 1.45
        sheet.points([at], [10.95], SLATE, dot_size(share), hollow=True, stroke_color=SLATE, stroke_width=0.6)
        sheet.text(f"{share:.0%}", at, 11.95, SLATE, 6, "center")
    sheet.text("Cells expressing", -0.6, 10.95, SLATE, 6, "right", dx=-4)
    steps = 40
    sheet.rects([5.3 + 4.2 * k / steps for k in range(steps)], [5.3 + 4.2 * (k + 1.3) / steps for k in range(steps)],
                [10.75] * steps, [11.15] * steps, [tint(SLATE, k / (steps - 1)) for k in range(steps)])
    sheet.text("Low", 5.3, 11.95, SLATE, 6)
    sheet.text("High", 9.6, 11.95, SLATE, 6, "right")
    return sheet.build()


def draw() -> ff.Document:
    return ff.plate([ff.PlateRow([embedding(), markers()], gap=0)], width=468, id="atlas")
