"""Three optimizers on an invented loss surface."""

from __future__ import annotations

import math

import finalfigure as ff

from sheet import INK, Sheet, axis, mix

GLACIER = ("#0B1B3F", "#173B6C", "#1F6F8B", "#3FA796", "#9AD0A5", "#E6EFC4", "#FBFAEC")
PATHS = {"Momentum": "#D97706", "Adam": "#E11D48", "Gradient descent": INK}
START = (-3.2, 2.0)
# The surface runs from -WIDE to WIDE and from -TALL to TALL.
WIDE, TALL = 3.6, 3.0


def loss(x: float, y: float) -> float:
    return (
        2.6 + 0.055 * (x * x + 1.4 * y * y) - 2.5 * math.exp(-((x - 1.9) ** 2 + (y + 0.9) ** 2) / 1.9)
        - 0.9 * math.exp(-((x + 1.4) ** 2 + (y - 1.1) ** 2) / 0.9) + 0.6 * math.exp(-((x - 0.6) ** 2 + (y - 1.3) ** 2) / 0.8)
        + 0.6 * math.exp(-((x + 1.6) ** 2 + (y + 1.8) ** 2) / 1.6)
    )


def slope(x: float, y: float) -> tuple[float, float]:
    e = 1e-4
    return (loss(x + e, y) - loss(x - e, y)) / (2 * e), (loss(x, y + e) - loss(x, y - e)) / (2 * e)


def walk(kind: str, steps: int) -> list[tuple[float, float]]:
    x, y = START
    vx = vy = sx = sy = 0.0
    path = [(x, y)]
    for t in range(1, steps + 1):
        gx, gy = slope(x, y)
        if kind == "Gradient descent":
            x, y = x - 0.10 * gx, y - 0.10 * gy
        elif kind == "Momentum":
            vx, vy = 0.95 * vx - 0.03 * gx, 0.95 * vy - 0.03 * gy
            x, y = x + vx, y + vy
        else:
            vx, vy = 0.9 * vx + 0.1 * gx, 0.9 * vy + 0.1 * gy
            sx, sy = 0.99 * sx + 0.01 * gx * gx, 0.99 * sy + 0.01 * gy * gy
            a, b = 1 - 0.9**t, 1 - 0.99**t
            x -= 0.12 * (vx / a) / (math.sqrt(sx / b) + 1e-8)
            y -= 0.12 * (vy / a) / (math.sqrt(sy / b) + 1e-8)
        path.append((x, y))
    return path


def rings(level: float, n: int = 110) -> list[tuple[list[float], list[float]]]:
    """Contour lines of ``loss`` at one level, by marching squares."""
    xs, ys = [-WIDE + 2 * WIDE * i / n for i in range(n + 1)], [-TALL + 2 * TALL * i / n for i in range(n + 1)]
    grid = [[loss(x, y) for x in xs] for y in ys]
    links: dict[tuple, list[tuple]] = {}
    where: dict[tuple, tuple[float, float]] = {}

    def cross(i: int, j: int, i2: int, j2: int) -> tuple:
        name = (i, j, i2, j2)
        a, b = grid[j][i], grid[j2][i2]
        t = (level - a) / (b - a)
        where[name] = (xs[i] + t * (xs[i2] - xs[i]), ys[j] + t * (ys[j2] - ys[j]))
        return name

    for j in range(n):
        for i in range(n):
            edges = [(i, j, i + 1, j), (i + 1, j, i + 1, j + 1), (i, j + 1, i + 1, j + 1), (i, j, i, j + 1)]
            hits = [cross(*e) for e in edges if (grid[e[1]][e[0]] < level) != (grid[e[3]][e[2]] < level)]
            for a, b in zip(hits[::2], hits[1::2], strict=True):
                links.setdefault(a, []).append(b)
                links.setdefault(b, []).append(a)
    lines = []
    while links:
        start = next((k for k, v in links.items() if len(v) == 1), next(iter(links)))
        path = [start]
        while links.get(path[-1]):
            here = path[-1]
            after = links[here].pop()
            links[after].remove(here)
            path.append(after)
        for name in path:
            if not links.get(name, True):
                del links[name]
        lines.append(([where[p][0] for p in path], [where[p][1] for p in path]))
    return lines


def surface() -> ff.FigureBuilder:
    ticks = [-3, -2, -1, 0, 1, 2, 3]
    sheet = Sheet("surface", 288, 252, frame=(30, 6, 8, 28), x=axis(-WIDE, WIDE, ticks), y=axis(-TALL, TALL, ticks),
                  x_title="Weight 1", y_title="Weight 2")
    nx, ny = 96, 80
    low, high = 0.45, 4.0

    def x_at(i: float) -> float:
        return min(WIDE, -WIDE + 2 * WIDE * i / nx)

    def y_at(j: float) -> float:
        return min(TALL, -TALL + 2 * TALL * j / ny)

    cells = [(i, j) for j in range(ny) for i in range(nx)]
    heights = [max(0.0, (loss(x_at(i + 0.5), y_at(j + 0.5)) - low) / (high - low)) for i, j in cells]
    # Each cell runs a little into the next, so no seam shows.
    sheet.rects([x_at(i) for i, _ in cells], [x_at(i + 1.25) for i, _ in cells], [y_at(j) for _, j in cells],
                [y_at(j + 1.25) for _, j in cells], [mix(GLACIER, round(160 * h**0.8) / 160) for h in heights])
    sheet.lines([(xs, ys, INK) for k in range(1, 18) for xs, ys in rings(0.4 + 0.22 * k)], 0.5, opacity=0.28)
    for (kind, color), steps in zip(PATHS.items(), (170, 110, 140), strict=True):
        xs, ys = zip(*walk(kind, steps), strict=True)
        sheet.line(xs, ys, "#FFFFFF", 3.2, opacity=0.85)
        sheet.line(xs, ys, color, 1.6)
        sheet.points([xs[-1]], [ys[-1]], color, 3.4, stroke_color="#FFFFFF", stroke_width=1.0)
    sheet.points([START[0]], [START[1]], INK, 3.0, stroke_color="#FFFFFF", stroke_width=1.0)
    sheet.text("Start", *START, INK, 7, weight=600, dx=6)
    return sheet.build()


def curves() -> ff.FigureBuilder:
    sheet = Sheet("curves", 152, 252, frame=(34, 6, 8, 28), x=axis(0, 110, [0, 50, 100]), y=axis(0, 3.6, [0, 1, 2, 3]),
                  x_title="Step", y_title="Loss", grid="x")
    shift = {"Momentum": 13, "Adam": -7, "Gradient descent": 8}
    for kind, color in PATHS.items():
        ys = [loss(x, y) for x, y in walk(kind, 110)]
        sheet.line(range(111), ys, color, 1.6)
        sheet.text(kind, 110, ys[-1], color, 7, "right", 600, dy=shift[kind])
    return sheet.build()


def draw() -> ff.Document:
    return ff.plate([ff.PlateRow([surface(), curves()], gap=0)], width=468, id="landscape")
