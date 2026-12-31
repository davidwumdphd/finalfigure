"""A small helper for figures with many layers.

A finalfigure figure draws every layer from one table. ``Sheet`` builds that table: each
call adds its own rows and one layer that draws only those rows. ``build`` returns an
ordinary ``ff.Figure``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from itertools import count

import finalfigure as ff

INK, SLATE, MUTED, LINE, AXIS = "#0F172A", "#64748B", "#94A3B8", "#E2E8F0", "#333333"
BLUE, ORANGE, GREEN, PURPLE, CRIMSON = "#3969AC", "#E68310", "#11A579", "#7F3C8D", "#BE123C"
TEAL, PINK, INDIGO = "#008695", "#E73F74", "#4B4B8F"
# Dark to light, for density and time.
DUSK = ("#1E1B4B", "#4C1D95", "#86198F", "#BE185D", "#E11D48", "#F97316", "#FBBF24", "#FEF3C7")
# Low, middle, high, for changes in either direction.
DIVERGING = ("#1E3A8A", "#3969AC", "#93B4DB", "#F8FAFC", "#F5A3A8", "#BE123C", "#6B0F24")

WHEEL = (BLUE, TEAL, GREEN, ORANGE, CRIMSON, PINK, PURPLE, INDIGO)
NIGHT = "#0B1020"
EMBER = (NIGHT, "#312E81", "#86198F", "#E11D48", "#FB923C", "#FEF3C7")
TAU = 2 * math.pi

_NUMBERS = ("x", "x2", "y", "y2", "theta", "theta2", "order")
Colors = str | Sequence[str]


def mix(stops: Sequence[str], t: float) -> str:
    """The color at ``t`` (0 to 1) along evenly spaced hex stops."""
    at = min(max(t, 0.0), 1.0) * (len(stops) - 1)
    i = min(int(at), len(stops) - 2)
    a, b = (tuple(int(stop[j:j + 2], 16) for j in (1, 3, 5)) for stop in stops[i:i + 2])
    return "#" + "".join(f"{round(p + (q - p) * (at - i)):02X}" for p, q in zip(a, b, strict=True))


def bump(x: float, center: float, width: float) -> float:
    return math.exp(-(((x - center) / width) ** 2))


def polar(r: float, turn: float) -> tuple[float, float]:
    """The point at radius ``r``, turning clockwise from the top."""
    return r * math.sin(turn), r * math.cos(turn)


def axis(low: float, high: float, ticks: dict[float, str] | Sequence[float]) -> ff.LinearScale:
    labels = ticks if isinstance(ticks, dict) else {t: f"{t:g}".replace("-", "−") for t in ticks}
    return ff.linear(domain=[low, high], ticks=list(labels), tick_labels=list(labels.values()))


class Sheet:
    """Layers drawn in the order they are added. Sizes are in points."""

    def __init__(
        self, name: str, width: float, height: float, *,
        frame: tuple[float, float, float, float], x: object, y: object,
        x_title: str = "", y_title: str = "", axes: str = "xy", grid: str = "",
    ) -> None:
        self._size, self._frame, self._scales = (width, height), frame, {"x": x, "y": y}
        self._titles, self._axes, self._grid = {"x": x_title, "y": y_title}, axes, grid
        self._name = name
        self._rows: list[dict[str, object]] = []
        self._layers: list[tuple[object, dict[str, str], str]] = []
        self._styles: dict[str, str] = {}
        self._texts: list[tuple[object, float, float]] = []
        self._ids = count()

    def _add(self, mark: object, color: Colors, series: Sequence[str] | None = None, **columns) -> Sheet:
        layer = f"c{len(self._layers)}"
        size = len(next(iter(columns.values())))
        colors = [color] * size if isinstance(color, str) else list(color)
        for i in range(size):
            style = f"{layer}/{series[i] if series else colors[i]}"
            self._styles.setdefault(style, colors[i])
            row = {name: float(values[i]) for name, values in columns.items()}
            self._rows.append({"key": f"r{next(self._ids):05d}", layer: style, **row})
        self._layers.append((mark, {name: name for name in columns}, layer))
        return self

    def background(self, color: str) -> Sheet:
        x, y = (self._scales[name].domain for name in "xy")
        return self.rects([x[0]], [x[1]], [y[0]], [y[1]], color)

    def line(self, xs, ys, color: str, width: float = 1.25, **style) -> Sheet:
        return self.lines([(xs, ys, color)], width, **style)

    def lines(self, paths: Sequence[tuple[Sequence[float], Sequence[float], str]], width: float = 1.0, **style) -> Sheet:
        """Lines of one weight, each its own color, through their points in the given order."""
        xs, ys, colors, series = [], [], [], []
        for i, (px, py, color) in enumerate(paths):
            xs.extend(px)
            ys.extend(py)
            colors += [color] * len(px)
            series += [f"p{i:04d}"] * len(px)
        return self._add(ff.line(width=width, **style), colors, series, x=xs, y=ys, order=range(len(xs)))

    def area(self, xs, low, high, color: str, opacity: float = 1.0) -> Sheet:
        """Fill between two curves."""
        return self._add(ff.area(fill=color, fill_opacity=opacity), color, x=xs, y=low, y2=high)

    def shade(self, xs: Sequence[float], low: Sequence[float], high: Sequence[float], stops: Sequence[str]) -> Sheet:
        """Fill between two curves with a color that runs through ``stops`` from left to right."""
        last = len(xs) - 1
        for i in range(0, last, 2):
            part = slice(i, i + 4)  # One step into the next strip, so no seam shows.
            self.area(xs[part], low[part], high[part], mix(stops, min(1.0, (i + 1) / last)))
        return self

    def points(self, xs, ys, color: Colors, r: float = 2.6, **style) -> Sheet:
        return self._add(ff.point(r=r, **{"stroke_width": 0, **style}), color, x=xs, y=ys)

    def across(self, x, x2, y, color: Colors, width: float = 1.0, **style) -> Sheet:
        """Horizontal strokes."""
        return self._add(ff.segment(width=width, **style), color, x=x, x2=x2, y=y)

    def up(self, x, y, y2, color: Colors, width: float = 1.0, **style) -> Sheet:
        """Vertical strokes."""
        return self._add(ff.segment(width=width, **style), color, x=x, y=y, y2=y2)

    def rects(self, x, x2, y, y2, color: Colors, **style) -> Sheet:
        return self._add(ff.rect_xy(**style), color, x=x, x2=x2, y=y, y2=y2)

    def arcs(self, x, y, start, end, color: Colors, radius: float, **style) -> Sheet:
        """Sectors, with angles in radians clockwise from the top."""
        return self._add(ff.arc(radius=radius, **style), color, x=x, y=y, theta=start, theta2=end)

    def text(
        self, content: str, x: float, y: float, color: str = INK, size: float = 7.0,
        align: str = "left", weight: int = 400, dx: float = 0.0, dy: float = 0.0, angle: float = 0.0,
    ) -> Sheet:
        """Text centered on ``y``. ``dx`` and ``dy`` move it right and down."""
        middle = 0.36 * size
        turned = math.radians(angle)
        mark = ff.text(
            content=content, fill=color, size=size, align=align, weight=weight, angle=angle,
            dx=dx - middle * math.sin(turned), dy=dy + middle * math.cos(turned),
        )
        self._texts.append((mark, x, y))
        return self

    def draw_axis(self, name: str, scale: ff.LinearScale | ff.LogScale, title: str) -> Sheet:
        """Draw one axis as marks, for when finalfigure's own pair of axes does not fit."""
        width, height = self._size
        left, right, top, bottom = self._frame
        across = name == "x"
        low, high = self._scales["y" if across else "x"].domain
        # One point, in the units of the other axis.
        unit = (high - low) / (height - top - bottom if across else width - left - right)
        start, stop = scale.domain
        n = len(scale.ticks)
        if across:
            self.across([start], [stop], [low], AXIS, 0.75)
            self.up(scale.ticks, [low - 3 * unit] * n, [low] * n, AXIS, 0.75)
            for at, label in zip(scale.ticks, scale.tick_labels, strict=True):
                self.text(label, at, low, align="center", dy=8.5)
            middle = math.sqrt(start * stop) if isinstance(scale, ff.LogScale) else (start + stop) / 2
            self.text(title, middle, low, size=8, align="center", dy=21)
        else:
            self.up([low], [start], [stop], AXIS, 0.75)
            self.across([low - 3 * unit] * n, [low] * n, scale.ticks, AXIS, 0.75)
            for at, label in zip(scale.ticks, scale.tick_labels, strict=True):
                self.text(label, low, at, align="right", dx=-5.25)
            self.text(title, low, (start + stop) / 2, size=8, align="center", dx=7 - left, angle=-90)
        return self

    def build(self) -> ff.FigureBuilder:
        if len(self._axes) == 1:
            # finalfigure hides both axes or neither, so a single axis is drawn here.
            self.draw_axis(self._axes, self._scales[self._axes], self._titles[self._axes])
        if isinstance(self._layers[0][0], ff.Area):
            # The first layer names the id column, and an area cannot. This one draws nothing.
            row = self._rows[0]
            self._rows.insert(0, {"key": "start", "start": "start", "x": row["x"], "y": row["y"], "y2": row["y"]})
            self._layers.insert(0, (ff.segment(), {"x": "x", "y": "y", "y2": "y2"}, "start"))
            self._styles["start"] = INK
        names = [name for name in _NUMBERS if any(name in row for row in self._rows)]
        layers = [layer for _, _, layer in self._layers]
        blank = {"key": "", **dict.fromkeys(names, 0.0), **dict.fromkeys(layers, "")}
        rows = [{**blank, **row} for row in self._rows]
        width, height = self._size
        figure = (
            ff.Figure({name: [row[name] for row in rows] for name in blank}, id=self._name)
            .size(width, height, unit="pt").frame(*self._frame).theme("house")
        )
        for i, (mark, channels, layer) in enumerate(self._layers):
            # An area is one shape, so its key names the shape and not a column.
            key = f"area-{i}" if isinstance(mark, ff.Area) else "key"
            figure = figure.add(mark, key=key, color=layer, **channels)
        for mark, x, y in self._texts:
            figure = figure.add(mark, x=ff.val(x), y=ff.val(y))
        colors = ff.categorical(
            layers[0], levels=list(self._styles), range=list(self._styles.values()), blank="skip",
        )
        figure = figure.scale(**self._scales, color=colors).guide(legend="none").guide(grid=self._grid or "none")
        if len(self._axes) < 2:
            return figure.guide(axis="none")
        for name, title in self._titles.items():
            figure = figure.guide(axis=name, title=title)
        return figure
