"""Electric field lines around four charges."""

from __future__ import annotations

import math

import finalfigure as ff

from sheet import NIGHT, TAU, Sheet, axis, mix


def draw() -> ff.FigureBuilder:
    charges = [(-1.25, 0.35, 1.0), (1.2, -0.45, -1.0), (0.35, 1.35, -0.55), (-0.5, -1.35, 0.55)]
    sheet = Sheet("field", 340, 255, frame=(0, 0, 0, 0), x=axis(-3.4, 3.4, []), y=axis(-2.55, 2.55, []), axes="")
    sheet.background(NIGHT)

    def push(x: float, y: float) -> tuple[float, float]:
        ex = ey = 0.0
        for cx, cy, q in charges:
            r3 = ((x - cx) ** 2 + (y - cy) ** 2 + 1e-4) ** 1.0
            ex, ey = ex + q * (x - cx) / r3, ey + q * (y - cy) / r3
        return ex, ey

    paths = []
    for cx, cy, q in charges:
        count = round(44 * abs(q))
        for i in range(count):
            turn = TAU * (i + 0.5) / count
            x, y, way = cx + 0.09 * math.cos(turn), cy + 0.09 * math.sin(turn), math.copysign(1, q)
            trail = [(x, y)]
            for _ in range(700):
                ex, ey = push(x, y)
                size = math.hypot(ex, ey)
                x, y = x + way * 0.018 * ex / size, y + way * 0.018 * ey / size
                if not (-3.37 < x < 3.37 and -2.52 < y < 2.52) or any(math.hypot(x - ox, y - oy) < 0.08 for ox, oy, _ in charges):
                    break
                trail.append((x, y))
            for s in range(0, len(trail) - 1, 9):
                part = trail[s:s + 11]
                strength = math.hypot(*push(*part[len(part) // 2]))
                paths.append(([p for p, _ in part], [p for _, p in part], mix(("#12355B", "#1B6E8C", "#2FB5A0", "#9BE3A5", "#FDF6B2"), min(1.0, 0.1 + strength / 3.6))))
    sheet.lines(paths, 0.85, opacity=0.9)
    for sign, color in ((1, "#F97316"), (-1, "#60A5FA")):
        own = [c for c in charges if c[2] * sign > 0]
        for cx, cy, q in own:
            sheet.points([cx], [cy], color, 6 + 4 * abs(q), stroke_color="#F8FAFC", stroke_width=1.0)
            sheet.text("+" if sign > 0 else "−", cx, cy, "#FFFFFF", 12, "center", 700)
    return sheet.build()
