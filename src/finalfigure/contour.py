"""Lines of equal height over a regular grid, by marching squares."""

import math
from dataclasses import dataclass

from finalfigure.spec.data import Table
from finalfigure.spec.nodes import CONTOUR_RESERVED_COLUMNS, ContourTransform

_ALONG_X = 0
_ALONG_Y = 1

Point = tuple[float, float]
Edge = tuple[int, int, int]  # direction, then the y and x index of its lower-left node


@dataclass(frozen=True)
class _Grid:
    x: list[float]
    y: list[float]
    z: list[list[float]]  # z[y_index][x_index]


def contour_table(table: Table, transform: ContourTransform) -> Table:
    """One row per vertex, in drawing order."""
    grid = _read_grid(table, transform)
    rows = []
    for level in transform.levels:
        for index, vertices in enumerate(_paths_for_level(grid, level)):
            path = f"{level.hex()}/{index}"
            rows += [(x, y, level.hex(), format(level, "g"), path, order, f"{path}/{order}")
                     for order, (x, y) in enumerate(vertices)]
    return Table.from_rows({
        transform.x: "f64", transform.y: "f64", "level_key": "str", "level": "str", "path": "str",
        "order": "i64", "contour_key": "str",
    }, rows)


def _read_grid(table: Table, transform: ContourTransform) -> _Grid:
    for column in table.columns:
        if column.name in CONTOUR_RESERVED_COLUMNS:
            raise ValueError(
                f"Contour input column {column.name!r} collides with a reserved contour output column")
    xs, ys, zs = (table.numbers(name, "Contour") for name in (transform.x, transform.y, transform.z))
    grid = _Grid(sorted(set(xs)), sorted(set(ys)), [])
    _check_spacing(grid.x, f"Contour x field {transform.x!r}")
    _check_spacing(grid.y, f"Contour y field {transform.y!r}")

    nodes: dict[Point, float] = {}
    for x, y, z in zip(xs, ys, zs, strict=True):
        if (x, y) in nodes:
            raise ValueError(f"Contour grid node ({x!r}, {y!r}) appears more than once")
        nodes[x, y] = z
    for y in grid.y:
        for x in grid.x:
            if (x, y) not in nodes:
                raise ValueError(f"Contour regular grid is missing node ({x!r}, {y!r})")
        grid.z.append([nodes[x, y] for x in grid.x])
    return grid


def _check_spacing(values: list[float], field: str) -> None:
    if len(values) < 2:
        raise ValueError(f"{field} must contain at least 2 distinct coordinates")
    steps = [b - a for a, b in zip(values, values[1:])]
    mean = math.fsum(steps) / len(steps)
    if not math.isfinite(mean):
        raise ValueError(f"{field} spacing overflows binary64")
    for i, step in enumerate(steps):
        if abs(step - mean) > 1e-6 * mean:
            raise ValueError(
                f"{field} is not uniformly spaced at index {i}: {values[i]!r} to {values[i + 1]!r} "
                f"(step {step!r}, mean {mean!r})")


# Where a line enters and leaves a cell, by which corners are high: bottom left 1, bottom
# right 2, top right 4, top left 8. The sides are Bottom, Right, Top and Left. High values
# stay on one side of every segment.
_SEGMENTS = {
    0: (), 1: ("BL",), 2: ("RB",), 3: ("RL",), 4: ("TR",), 6: ("TB",), 7: ("TL",), 8: ("LT",),
    9: ("BT",), 11: ("RT",), 12: ("LR",), 13: ("BR",), 14: ("LB",), 15: (),
}
# Opposite corners are high, so the height of the center decides which pair is joined.
_SADDLES = {
    (5, True): ("BR", "TL"), (5, False): ("BL", "TR"),
    (10, True): ("LB", "RT"), (10, False): ("RB", "LT"),
}


def _paths_for_level(grid: _Grid, level: float) -> list[list[Point]]:
    # Each edge has at most one segment in and one out, so the segments form open paths
    # and closed rings.
    successors: dict[Edge, Edge] = {}
    for j, (low, high) in enumerate(zip(grid.z, grid.z[1:])):
        for i in range(len(grid.x) - 1):
            bl, br, tr, tl = low[i], low[i + 1], high[i + 1], high[i]
            case = (bl > level) + 2 * (br > level) + 4 * (tr > level) + 8 * (tl > level)
            segments = _SEGMENTS[case] if case in _SEGMENTS else _SADDLES[case, (bl + br + tr + tl) / 4.0 > level]
            sides = {"B": (_ALONG_X, j, i), "T": (_ALONG_X, j + 1, i),
                     "L": (_ALONG_Y, j, i), "R": (_ALONG_Y, j, i + 1)}
            for start, end in segments:
                successors[sides[start]] = sides[end]
    if not successors:
        raise ValueError(
            f"Contour level {level!r} produced no edge crossings: no grid "
            "edge spans it (every z value is <= the level, or every z value "
            "is > the level)"
        )

    paths = [_vertices(grid, level, _trace(start, successors))
             for start in sorted(successors.keys() - set(successors.values()))]
    while successors:
        paths.append(_vertices(grid, level, _trace(min(successors), successors)))
    return paths


def _trace(edge: Edge, successors: dict[Edge, Edge]) -> list[Edge]:
    """Remove and return the path from ``edge``; a ring ends where it began."""
    path = [edge]
    while edge in successors:
        edge = successors.pop(edge)
        path.append(edge)
    return path


def _crossing(grid: _Grid, level: float, edge: Edge) -> Point:
    """Where the level crosses an edge, measured from its lower end."""
    direction, j, i = edge
    first, second = (j, i), ((j, i + 1) if direction == _ALONG_X else (j + 1, i))
    low, high = (second, first) if grid.z[j][i] > level else (first, second)
    (lj, li), (hj, hi) = low, high
    z_low = grid.z[lj][li]
    span = grid.z[hj][hi] - z_low
    if not math.isfinite(span):
        raise ValueError(f"Contour z span on edge {first}-{second} overflows binary64 at level {level!r}; rescale z")
    t = (level - z_low) / span
    return (grid.x[li] + t * (grid.x[hi] - grid.x[li]), grid.y[lj] + t * (grid.y[hj] - grid.y[lj]))


def _vertices(grid: _Grid, level: float, edges: list[Edge]) -> list[Point]:
    """The points of one path without repeats; a ring's last point is its first."""
    points: list[Point] = []
    for edge in edges:
        point = _crossing(grid, level, edge)
        if not points or point != points[-1]:
            points.append(point)
    closed = edges[0] == edges[-1]
    distinct = len(set(points))
    if distinct < (3 if closed else 2):
        shape = "closed ring" if closed else "open path"
        raise ValueError(
            f"Contour {shape} at level {level!r} has only {distinct} "
            f"distinct vertices: the level coincides with a plateau of z "
            f"values near {points[0]!r}; nudge the level off the data values"
        )
    return points
