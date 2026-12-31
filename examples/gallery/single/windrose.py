"""Wind direction and speed over a year (simulated)."""

from __future__ import annotations

import math

import finalfigure as ff

from sheet import INK, LINE, SLATE, TAU, Sheet, axis, bump, polar


def draw() -> ff.FigureBuilder:
    speeds = [("0 to 3", "#D9F0E3"), ("3 to 6", "#8FD3C1"), ("6 to 9", "#3FA7B5"), ("9 to 12", "#2B6CA3"), ("Over 12 m/s", "#312E81")]
    n = 24
    sheet = Sheet("windrose", 300, 300, frame=(0, 0, 0, 0), x=axis(-150, 150, []), y=axis(-150, 150, []), axes="")
    for share, r in ((9, 117), (6, 78), (3, 39)):
        ring = [polar(r, TAU * i / 120) for i in range(121)]
        sheet.line([x for x, _ in ring], [y for _, y in ring], LINE, 0.75)
    for i in range(8):
        x, y = polar(117, TAU * i / 8)
        sheet.line([0, x], [0, y], LINE, 0.75)
    total = [1.2 + 7.6 * bump((i - 15.5 + n / 2) % n - n / 2, 0, 3.1) + 3.7 * bump((i - 3 + n / 2) % n - n / 2, 0, 2.1) + 0.5 * math.sin(i * 2.4) for i in range(n)]
    for k in reversed(range(5)):
        reach = [t * (0.16 + 0.21 * k if k < 4 else 1) ** (1.25 - 0.05 * t) for t in total]
        for i in range(n):
            sheet.arcs([0], [0], [TAU * (i - 0.44) / n], [TAU * (i + 0.44) / n], speeds[k][1], 13 * reach[i], stroke_color="#FFFFFF", stroke_width=0.5)
    for name, i in (("N", 0), ("E", 2), ("S", 4), ("W", 6)):
        x, y = polar(128, TAU * i / 8)
        sheet.text(name, x, y, INK, 11, "center", 700)
    for share, r in ((3, 39), (6, 78), (9, 117)):
        x, y = polar(r, TAU * 0.375)
        sheet.text(f"{share}%", x, y, SLATE, 7, "center")
    for k, (name, color) in enumerate(speeds):
        sheet.points([-141], [-94 - 11 * k], color, 3.4)
        sheet.text(name, -134, -94 - 11 * k, INK, 7)
    return sheet.build()
