"""Simulated gene expression: a volcano plot and a clustered heatmap."""

from __future__ import annotations

import math
from random import Random

import finalfigure as ff

from sheet import BLUE, CRIMSON, DIVERGING, INK, MUTED, ORANGE, SLATE, Sheet, axis, mix

NAMED = {
    "KLF2": (-3.4, 14.8), "SOCS3": (3.7, 16.2), "IRF7": (4.3, 12.1), "CCL5": (2.8, 18.4), "MX1": (5.1, 9.6),
    "GZMB": (2.2, 13.2), "TXNIP": (-4.2, 11.0), "S1PR1": (-2.6, 17.3), "BACH2": (-3.0, 9.4), "IFIT3": (3.3, 8.1),
}


def volcano() -> ff.FigureBuilder:
    rng = Random(21)
    sheet = Sheet(
        "volcano", 226, 250, frame=(30, 6, 14, 28), x=axis(-6, 6, [-6, -4, -2, 0, 2, 4, 6]), y=axis(-0.4, 20, [0, 5, 10, 15, 20]),
        x_title="Fold change (log2)", y_title="Significance (−log10 P)", grid="x",
    )
    quiet, up, down = [], [], []
    for _ in range(2600):
        change = rng.gauss(0, 1.12)
        score = min(17.0, max(0.0, abs(change) ** 1.75 * rng.uniform(0.1, 1.5) * (1 + rng.expovariate(2.2)) + rng.expovariate(1.6)))
        if abs(change) < 1 or score < 2:
            quiet.append((change, score))
        elif change > 0:
            up.append((change, score))
        else:
            down.append((change, score))
    for group, color, r, alpha in ((quiet, "#CBD5E1", 0.9, 0.7), (down, BLUE, 1.4, 0.6), (up, CRIMSON, 1.4, 0.6)):
        sheet.points(*zip(*group, strict=True), color, r, opacity=alpha)
    sheet.across([-6], [6], [2], SLATE, 0.6, dash=(3.0, 2.0))
    sheet.up([-1, 1], [-0.4] * 2, [20] * 2, SLATE, 0.6, dash=(3.0, 2.0))
    for gene, (x, y) in NAMED.items():
        color, align, dx = (CRIMSON, "left", 5) if x > 0 else (BLUE, "right", -5)
        sheet.points([x], [y], color, 2.8, stroke_color=INK, stroke_width=0.75)
        sheet.text(gene, x, y, INK, 7, align, 600, dx=dx)
    named_up = sum(x > 0 for x, _ in NAMED.values())
    sheet.text(f"{len(down) + len(NAMED) - named_up} lower", -6, 20, BLUE, 7, weight=600, dx=5, dy=-6)
    sheet.text(f"{len(up) + named_up} higher", 6, 20, CRIMSON, 7, "right", 600, dx=-2, dy=-6)
    return sheet.build()


def cluster(rows: list[list[float]]) -> tuple[list[int], list[tuple[float, float, float, float, float]], float]:
    """Average-linkage clustering: leaf order, and (left, right, left height, right height, height) for each join."""
    def apart(a: list[int], b: list[int]) -> float:
        return sum(math.dist(rows[i], rows[j]) for i in a for j in b) / (len(a) * len(b))

    groups: list[tuple[list[int], float, object]] = [([i], 0.0, i) for i in range(len(rows))]
    while len(groups) > 1:
        pairs = [(apart(groups[i][0], groups[j][0]), i, j) for i in range(len(groups)) for j in range(i)]
        height, i, j = min(pairs)
        first, second = sorted((groups[i], groups[j]), key=lambda group: min(group[0]))
        joined = (first[0] + second[0], height, (first, second))
        groups = [group for k, group in enumerate(groups) if k not in (i, j)] + [joined]
    order, joins = groups[0][0], []

    def place(group: tuple) -> float:
        _, height, parts = group
        if isinstance(parts, int):
            return order.index(parts) + 0.5
        left, right = place(parts[0]), place(parts[1])
        joins.append((left, right, parts[0][1], parts[1][1], height))
        return (left + right) / 2

    place(groups[0])
    return order, joins, groups[0][1]


def heatmap() -> ff.FigureBuilder:
    rng = Random(4)
    arms = ["Control"] * 7 + ["Treated"] * 8
    genes = [
        "SOCS3", "IRF7", "CCL5", "MX1", "GZMB", "IFIT3", "ISG15", "STAT1", "CXCL9", "KLF2",
        "TXNIP", "S1PR1", "BACH2", "LEF1", "SELL", "CCR7", "FOXP1", "TBX21", "PRDM1", "HAVCR2",
    ]
    pull = [2.0] * 9 + [-1.9] * 8 + [1.1] * 3
    strength = [0.35 + 0.95 * rng.random() for _ in arms]
    data = [[(p * s if arm == "Treated" else -p * 0.75 * s) * (0.6 + 0.5 * rng.random()) + rng.gauss(0, 0.42)
             for arm, s in zip(arms, strength, strict=True)] for p in pull]
    row_order, row_joins, row_top = cluster(data)
    col_order, col_joins, col_top = cluster([list(column) for column in zip(*data, strict=True)])
    n, m = len(genes), len(arms)
    sheet = Sheet("heatmap", 214, 250, frame=(4, 4, 6, 6), x=axis(-3.4, 19.2, []), y=axis(24.2, -5.0, []), axes="")
    cells = [(c, r, data[row_order[r]][col_order[c]]) for r in range(n) for c in range(m)]
    sheet.rects([c + 0.03 for c, _, _ in cells], [c + 0.97 for c, _, _ in cells], [r + 0.03 for _, r, _ in cells],
                [r + 0.97 for _, r, _ in cells], [mix(DIVERGING, 0.5 + v / 5.2) for *_, v in cells])
    sheet.rects([c + 0.03 for c in range(m)], [c + 0.97 for c in range(m)], [-1.0] * m, [-0.3] * m,
                [ORANGE if arms[i] == "Treated" else MUTED for i in col_order])
    # Each join is a bracket: up from one branch, over, and down to the other.
    brackets = []
    for a, b, height_a, height_b, top in col_joins:
        brackets.append(((a, a, b, b), [-1.4 - 3.1 * h / col_top for h in (height_a, top, top, height_b)], SLATE))
    for a, b, height_a, height_b, top in row_joins:
        brackets.append(([-0.4 - 2.8 * h / row_top for h in (height_a, top, top, height_b)], (a, a, b, b), SLATE))
    sheet.lines(brackets, 0.6)
    for r, i in enumerate(row_order):
        sheet.text(genes[i], m, r + 0.5, INK, 6.5, dx=4)
    for x, name, color in ((0.3, "Control", MUTED), (4.2, "Treated", ORANGE)):
        sheet.points([x], [22.4], color, 2.6)
        sheet.text(name, x, 22.4, INK, 6.5, dx=5)
    steps = 48
    left, width = 9.0, 6.0
    sheet.rects([left + width * k / steps for k in range(steps)], [left + width * (k + 1.4) / steps for k in range(steps)],
                [22.0] * steps, [22.8] * steps, [mix(DIVERGING, k / (steps - 1)) for k in range(steps)])
    for at, label in ((0, "−2.5"), (0.5, "0"), (1, "2.5")):
        sheet.text(label, left + width * at, 23.6, SLATE, 6, "center")
    return sheet.build()


def draw() -> ff.Document:
    return ff.plate([ff.PlateRow([volcano(), heatmap()], gap=0)], width=468, id="expression")
