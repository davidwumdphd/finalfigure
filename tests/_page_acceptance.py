"""The seven-panel page that a person approved, shared by its tests and the review tools."""

from __future__ import annotations

import math
import runpy
import sys
from pathlib import Path
from random import Random

import finalfigure as ff

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ID = "page-showcase"
FIXTURE_ROOT = ROOT / "tests/fixtures/cartesian" / FIXTURE_ID
GALLERY = ROOT / "examples/gallery"
sys.path.append(str(GALLERY))

from expression import cluster  # noqa: E402
from sheet import (  # noqa: E402
    BLUE, CRIMSON, DIVERGING, GREEN, INK, MUTED, ORANGE, SLATE, Sheet, axis, mix,
)


def resized(
    name: str, *, width: float, height: float, frame: tuple[float, float, float, float], scale: float,
    drop: dict[str, float] | None = None,
) -> ff.FigureBuilder:
    """A single gallery plot at another size.

    Marks shrink by ``scale``, and text to 7 or 8 points. ``drop`` names text whose distance
    below its anchor shrinks by a different amount.
    """
    plot = runpy.run_path(str(GALLERY / f"single/{name}.py"))["draw"]()
    layers = []
    for layer in plot.spec().layers:
        mark = layer.mark
        if isinstance(mark, ff.Text):
            size = 7.0 if mark.size * scale <= 7.4 else 8.0
            # Sheet moves text to center it on its anchor. That part follows the text size.
            turn = math.radians(mark.angle)
            across, down = -0.36 * math.sin(turn), 0.36 * math.cos(turn)
            mark = mark.clone(
                size=size,
                dx=(mark.dx - across * mark.size) * scale + across * size,
                dy=(mark.dy - down * mark.size) * (drop or {}).get(mark.content, scale) + down * size,
            )
        else:
            lengths = {length: getattr(mark, length, None) for length in ("r", "radius", "width", "stroke_width")}
            mark = mark.clone(**{length: value * scale for length, value in lengths.items() if value})
        layers.append(layer.clone(mark=mark))
    return plot._with(layers=layers).size(width, height, unit="pt").frame(*frame)


def dots() -> ff.FigureBuilder:
    """Four clouds of points, with eight large ones whose labels were placed by hand."""
    rng = Random(9)
    clouds = {"Lung": (BLUE, 7.6, 60), "Colon": (ORANGE, 5.4, 63), "Breast": (CRIMSON, 7.0, 84), "Skin": (GREEN, 5.9, 24)}
    named = {
        "Lung-A": (8.75, 58), "Lung-B": (7.5, 44), "Colon-A": (5.45, 76), "Colon-B": (4.7, 44),
        "Breast-A": (8.35, 84), "Breast-B": (6.3, 91), "Skin-A": (6.95, 25), "Skin-B": (4.85, 27),
    }
    rows = []
    for tissue, (_, x, y) in clouds.items():
        for i in range(170):
            a, b = rng.gauss(0, 1), rng.gauss(0, 1)
            rows.append({
                "id": f"{tissue}{i}", "x": round(min(9.4, max(3.4, x + 0.62 * a)), 2),
                "y": round(min(99, max(2, y + 5 * a + 5.5 * b)), 1), "cloud": tissue, "named": "", "label": "",
            })
    for name, (x, y) in named.items():
        rows.append({"id": name, "x": x, "y": y, "cloud": "", "named": name.split("-")[0], "label": name})
    percents = [0, 25, 50, 75, 100]
    return (
        ff.Figure(rows, id="dots")
        .add(ff.point(r=1.7, opacity=0.4), key="id", x="x", y="y", color="cloud")
        .add(ff.point(r=4.4, stroke_color=INK, stroke_width=0.9), key="id", x="x", y="y", color="named")
        .annotate(ff.direct_labels(id="cell-labels", text="label", from_layer=1))
        .annotation_overrides("annotations.json")
        .frame(38, 6, 14, 28)
        .style(leader_width_pt=0)
        .scale(
            x=axis(3.2, 9.6, [4, 5, 6, 7, 8, 9]), y=axis(0, 102, {p: f"{p}%" for p in percents}),
            color=ff.categorical("cloud", levels=list(clouds), range=[c for c, *_ in clouds.values()], blank="skip"),
        )
        .guide(axis="x", title="Potency (pIC50)").guide(axis="y", title="Cells killed").guide(legend="none")
    )


def heatmap() -> ff.FigureBuilder:
    """Simulated gene expression in two groups, with its clustering."""
    rng = Random(4)
    arms = ["Control"] * 9 + ["Treated"] * 10
    genes = ["SOCS3", "IRF7", "CCL5", "MX1", "GZMB", "STAT1", "KLF2", "TXNIP", "S1PR1", "BACH2", "LEF1", "TBX21", "PRDM1"]
    pull = [2.0] * 6 + [-1.9] * 5 + [1.1] * 2
    strength = [0.35 + 0.95 * rng.random() for _ in arms]
    data = [[(p * s if arm == "Treated" else -p * 0.75 * s) * (0.6 + 0.5 * rng.random()) + rng.gauss(0, 0.42)
             for arm, s in zip(arms, strength, strict=True)] for p in pull]
    row_order, row_joins, row_top = cluster(data)
    col_order, col_joins, col_top = cluster([list(column) for column in zip(*data, strict=True)])
    n, m = len(genes), len(arms)
    sheet = Sheet("heatmap", 242, 225, frame=(4, 36, 14, 28), x=axis(-2.6, m, []), y=axis(n + 2.6, -4.2, []), axes="")
    cells = [(c, r, data[row_order[r]][col_order[c]]) for r in range(n) for c in range(m)]
    sheet.rects([c + 0.03 for c, *_ in cells], [c + 0.97 for c, *_ in cells], [r + 0.04 for _, r, _ in cells],
                [r + 0.96 for _, r, _ in cells], [mix(DIVERGING, 0.5 + v / 5.2) for *_, v in cells])
    sheet.rects([c + 0.03 for c in range(m)], [c + 0.97 for c in range(m)], [-0.85] * m, [-0.25] * m,
                [ORANGE if arms[i] == "Treated" else MUTED for i in col_order])
    brackets = [((a, a, b, b), [-1.1 - 3 * h / col_top for h in (p, top, top, q)], SLATE) for a, b, p, q, top in col_joins]
    brackets += [([-0.3 - 2.2 * h / row_top for h in (p, top, top, q)], (a, a, b, b), SLATE) for a, b, p, q, top in row_joins]
    sheet.lines(brackets, 0.6)
    for r, i in enumerate(row_order):
        sheet.text(genes[i], m, r + 0.5, dx=4)
    key = n + 1.6
    for x, name, color in ((0.4, "Control", MUTED), (4.6, "Treated", ORANGE)):
        sheet.points([x], [key], color, 2.6)
        sheet.text(name, x, key, dx=5)
    steps = range(40)
    sheet.rects([12 + 5 * k / 40 for k in steps], [12 + 5 * (k + 1.3) / 40 for k in steps],
                [n + 1.3] * 40, [n + 1.9] * 40, [mix(DIVERGING, k / 39) for k in steps])
    sheet.text("Low", 12, key, SLATE, align="right", dx=-4)
    sheet.text("High", 17.15, key, SLATE, dx=4)
    return sheet.build()


def page_builder() -> ff.PageBuilder:
    round_ones = [
        resized(name, width=160, height=160, frame=(0, 0, 0, 0), scale=160 / 300, drop={"Gut": 0.6, "bacteria": 0.6})
        for name in ("sunburst", "connectome", "phylogeny")
    ]
    ranks = resized(
        "ranks", width=288, height=215, frame=(8, 50, 8, 28), scale=0.78,
        drop={str(year): 1.0 for year in range(2016, 2027)},
    )
    hexbin = resized("hexbin", width=204, height=215, frame=(30, 0, 8, 28), scale=174 / 260)
    return (
        ff.page(id=FIXTURE_ID, size="letter", margins=54, row_gap=13, unit="pt", labels="A", label_size=10, label_weight=700)
        .row([dots(), heatmap()], widths=[250, 242], height=225, gap=12, unit="pt")
        .row(round_ones, widths=[160, 160, 160], height=160, gap=12, unit="pt")
        .row([ranks, hexbin], widths=[288, 204], height=215, gap=12, unit="pt")
    )
