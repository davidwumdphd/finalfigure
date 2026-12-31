"""Random stacks of layers over the same data. Every layer must put a group at one place, at
the values worked out here, in the color the legend gives it, in every style."""

import random
from collections import defaultdict

import pytest
from _marks_cases import _walk

import finalfigure as ff
from finalfigure.geom import RGB, GlyphRun, Markers, Path

WHITE = RGB(1.0, 1.0, 1.0)


def _ink(path: Path) -> RGB:
    """The color that names the group: the fill, or the outline of a hollow mark."""
    return path.fill if path.fill and path.fill != WHITE and path.fill_opacity != 0 else path.stroke.color


@pytest.mark.parametrize("theme", ["house", "publication", "presentation", "nejm"])
@pytest.mark.parametrize("seed", range(30))
def test_layers_agree(seed: int, theme: str) -> None:
    rng = random.Random(seed)
    visits, arms, across = ["pre", "week 1", "week 9"], rng.sample(["Drug", "Sham", "Both"], rng.choice([2, 3])), seed % 3 == 0
    cells = {(visit, arm): [round(rng.uniform(-20, 60), 1) for _ in range(rng.choice([2, 3, 5]))] if rng.random() < 0.9 else [0.1] * 3
             for visit in visits for arm in arms if visit != "pre" or arm != arms[0] or rng.random() < 0.7}
    rows = [(visit, arm, value) for (visit, arm), values in cells.items() for value in values]
    rng.shuffle(rows)
    data = dict(zip(("visit", "arm", "v"), map(list, zip(*rows))))
    each = ff.summary("v", ["visit", "arm"], error="range")
    layers = {"bar": (ff.bar(fill_opacity=rng.choice([0, 1])), "center"), "dots": (ff.point(), "center"), "line": (ff.line(), "center"),
              "band": (ff.area(fill_opacity=0.3), None), "ci": (ff.segment(cap=rng.choice([0, 4])), None)}
    names = rng.sample(sorted(layers), rng.choice([2, 3, 4]))
    colored = rng.choice(names)
    plot = ff.Figure(data).size(6, 4.5).theme(theme)
    side = colored if colored != "band" and rng.random() < 0.7 else None
    for name in names:
        if name == "line" and across:
            continue
        mark, value = layers[name]
        ends = {"x": value, "y": "visit"} if across else {"x": "visit", "y": value}
        if value is None:
            ends = {"x": "low", "x2": "high", "y": "visit"} if across else {"x": "visit", "y": "low", "y2": "high"}
        dark = name != colored and name in ("ci", "line") and rng.random() < 0.5
        group = {rng.choice(["detail", "dodge"]) if side else "detail": "arm"} if dark and name == "line" else {} if dark else {"color": "arm"}
        plot = plot.add(mark, each, **ends, **group, **({"dodge": "arm"} if name == side else {}))
    if across and colored == "line":
        plot = plot.add(ff.point(), each, x="center", y="visit", color="arm")
    plot = plot.scale(**{"y" if across else "x": ff.band(visits), "x" if across else "y": ff.linear(domain=[-100, 100], ticks=[-100, 0, 100])})
    plot = plot.frame(left=80, right=100, top=60, bottom=60)
    doc = plot.resolve()

    legend, swatch = {}, None
    for group, item in _walk(doc.root):
        if group.role == "legend" and isinstance(item, Path):
            swatch = _ink(item)
        elif group.role == "legend" and isinstance(item, GlyphRun) and swatch:
            legend[swatch] = item.text
            swatch = None
    assert sorted(legend.values()) == sorted(arms)

    start, length = (80.0, 6 * 72 - 180.0) if across else (60.0, 4.5 * 72 - 120.0)
    band = (4.5 * 72 - 120.0 if across else 6 * 72 - 180.0) / 3
    symbols = {symbol.id: symbol.path for symbol in doc.symbols}
    seen: dict[str, set[float]] = defaultdict(set)

    def check(at: float, value: float, arm: str | None) -> None:
        """The arm that has this value here, at the arm's one distance from the visit."""
        place = (at - (60.0 if across else 80.0)) / band
        visit = visits[int(place)]
        shift = round((place - int(place) - 0.5) * band, 1)
        number = (value - start) / length * 200 - 100
        number = number if across else -number
        found = [own for own in ([arm] if arm else arms) if (visit, own) in cells and any(
            abs(number - want) < 0.05 for v in [cells[visit, own]] for want in (0, min(v), max(v), sum(v) / len(v)))]
        assert found, (visit, arm, number)
        if arm:
            seen[arm].add(shift)
        else:
            seen["dark"].add(shift)

    for group, item in _walk(doc.root):
        if group.role != "mark":
            continue
        if isinstance(item, Markers):
            arm = legend[_ink(symbols[item.symbol_id])]
            for x, y in item.positions:
                check(*((y, x) if across else (x, y)), arm)
        elif isinstance(item, Path):
            points = list(zip(item.points[::2], item.points[1::2]))
            if item.verbs[-1] == "Z" and "area" not in group.id:  # a bar, by its middle
                (x0, x1), (y0, y1) = ((min(axis), max(axis)) for axis in zip(*points))
                points = [((x0 + x1) / 2, y) for y in (y0, y1)] if not across else [(x, (y0 + y1) / 2) for x in (x0, x1)]
            elif item.verbs[-1] != "Z":
                pairs = list(zip(points[::2], points[1::2])) if item.verbs.count("M") > 1 else []
                along = 0 if across else 1
                points = [p for a, b in pairs if a[along] != b[along] for p in (a, b)] if pairs else points
            for x, y in points:
                check(*((y, x) if across else (x, y)), legend.get(_ink(item)))
    dark = seen.pop("dark", set())
    assert all(max(shifts) - min(shifts) <= 0.2 for shifts in seen.values())
    assert all(any(abs(shift - own) <= 0.2 for shifts in seen.values() for own in shifts) for shift in dark)
