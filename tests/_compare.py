"""Where a drawing's marks sit, and how it differs from a frozen reference drawing."""

from __future__ import annotations

import math

from finalfigure import geom

Points = list[tuple[float, float]]


def mark_points(doc: geom.Document) -> dict[str, Points]:
    """Page positions of each mark's outline, or of the point itself, by stable key."""
    out: dict[str, Points] = {}

    def record(key: str, points: Points) -> None:
        assert key not in out, f"two marks are keyed {key!r}"
        out[key] = points

    for item, t, _, _ in geom._placed_items(doc.root):
        if isinstance(item, geom.Markers) and item.keys is not None:
            for key, (x, y) in zip(item.keys, item.positions, strict=True):
                record(key, [geom._apply(t, x, y)])
        elif isinstance(item, geom.Group) and item.role == "mark":
            children = [child for _, child in item.items]
            if any(isinstance(child, (geom.Group, geom.Markers)) for child in children):
                continue
            outline = [
                geom._apply(t, pos.x + x, pos.y + y) for pos, path in item.items if isinstance(path, geom.Path)
                for x, y in zip(path.points[::2], path.points[1::2], strict=True)
            ]
            if outline:
                record(item.id, outline)
    return out


def _center(points: Points) -> tuple[float, float]:
    xs, ys = zip(*points)
    return sum(xs) / len(xs), sum(ys) / len(ys)


def mark_centroids(doc: geom.Document) -> dict[str, tuple[float, float]]:
    return {key: _center(points) for key, points in mark_points(doc).items()}


def plot_rect(doc: geom.Document) -> tuple[float, float, float, float]:
    """The plot area as (x, y, width, height) on the page."""
    for item, t, _, _ in geom._placed_items(doc.root):
        if isinstance(item, geom.Group) and item.role == "panel" and item.clip is not None:
            return *geom._apply(t, item.clip.x, item.clip.y), item.clip.w, item.clip.h
    raise ValueError("the drawing has no plot area")


def differences(doc: geom.Document, reference: dict) -> list[str]:
    """Marks more than 1.5 pt away, a plot area more than 2% off, and any text that differs.

    Lines are compared at every vertex and other marks at their center.
    """
    ours, lines = mark_points(doc), reference.get("vertices", {})
    theirs = {key: [center] for key, center in reference["marks"].items()} | lines
    found = [f"mark {key!r} is in one drawing only" for key in sorted(set(ours) ^ set(theirs))]
    for key in sorted(set(ours) & set(theirs)):
        points = ours[key] if key in lines else [_center(ours[key])]
        if len(points) != len(theirs[key]):
            found.append(f"mark {key!r} has {len(points)} points, not {len(theirs[key])}")
        elif (off := max(map(math.dist, points, theirs[key]))) > 1.5:
            found.append(f"mark {key!r} is {off:.2f} pt away")
    (*_, width, height), (*_, wide, high) = plot_rect(doc), reference["plot_rect"]
    if abs(width * height / (wide * high) - 1) > 0.02:
        found.append(f"the plot area is {width:g} by {height:g} pt, not {wide:g} by {high:g}")
    texts = {
        (item.text, group.role) for group, *_ in geom._placed_items(doc.root) if isinstance(group, geom.Group)
        for _, item in group.items if isinstance(item, geom.GlyphRun)
    }
    theirs_too = set(map(tuple, reference["text"]))
    found += [f"text {text!r} ({role}) is in one drawing only" for text, role in sorted(texts ^ theirs_too)]
    return found
