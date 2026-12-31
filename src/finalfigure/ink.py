"""Where a drawing puts ink, from its paths and font outlines.

A square-ended line has no ink past its ends, so strokes are not widened by half their
width all round. Glyph positions here are points, while ``text.ink_box`` takes font units.
Every export cuts sharp corners at the same miter limit of 4.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass

from . import geom
from .geom import _apply, _placed_items
from .fonts import FaceSet, face_requirement, inter_faces
from .text import font_metrics, glyph_bounds, glyph_outline

MITER_LIMIT = 4.0

_INF = float("inf")


@dataclass(frozen=True, slots=True)
class InkBox:
    """An axis-aligned ink extent in pt, y-down (page space)."""

    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def is_empty(self) -> bool:
        return self.x0 > self.x1 or self.y0 > self.y1

    def union(self, other: InkBox) -> InkBox:
        if self.is_empty:
            return other
        if other.is_empty:
            return self
        return InkBox(min(self.x0, other.x0), min(self.y0, other.y0),
                      max(self.x1, other.x1), max(self.y1, other.y1))

    def overflow(self, x0: float, y0: float, x1: float, y1: float) -> tuple[
            float, float, float, float]:
        """Per-side overflow past the rect; 0.0 where the side is inside."""
        if self.is_empty:
            return (0.0, 0.0, 0.0, 0.0)
        return (max(0.0, x0 - self.x0), max(0.0, y0 - self.y0),
                max(0.0, self.x1 - x1), max(0.0, self.y1 - y1))


EMPTY = InkBox(_INF, _INF, -_INF, -_INF)


def _box(points: list[tuple[float, float]]) -> InkBox:
    if not points:
        return EMPTY
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return InkBox(min(xs), min(ys), max(xs), max(ys))


def _cubic_extrema(p0: float, p1: float, p2: float, p3: float) -> list[float]:
    """The ends of the curve and its true extremes on one axis, not its control points."""
    out = [p0, p3]
    # B'(t) = 3[(p1-p0)(1-t)^2 + 2(p2-p1)(1-t)t + (p3-p2)t^2] -> at^2 + bt + c
    a = -p0 + 3.0 * p1 - 3.0 * p2 + p3
    b = 2.0 * (p0 - 2.0 * p1 + p2)
    c = p1 - p0
    def _eval(t: float) -> float:
        u = 1.0 - t
        return (u * u * u * p0 + 3.0 * u * u * t * p1
                + 3.0 * u * t * t * p2 + t * t * t * p3)
    if abs(a) < 1e-12:
        if abs(b) > 1e-12:
            t = -c / b
            if 0.0 < t < 1.0:
                out.append(_eval(t))
        return out
    disc = b * b - 4.0 * a * c
    if disc < 0.0:
        return out
    root = disc ** 0.5
    for t in ((-b + root) / (2.0 * a), (-b - root) / (2.0 * a)):
        if 0.0 < t < 1.0:
            out.append(_eval(t))
    return out


_Seg = tuple  # ("L", p, q) | ("C", p, c1, c2, q)


def _subpaths(path: geom.Path) -> list[tuple[list[_Seg], bool]]:
    """Segments and closure of each subpath. Curves stay curves: points sampled along
    them would count as corners."""
    subs: list[tuple[list[_Seg], bool]] = []
    cur: list[_Seg] = []
    pts = path.points
    i = 0
    start = last = (0.0, 0.0)
    for verb in path.verbs:
        if verb == "M":
            if cur:
                subs.append((cur, False))
            cur = []
            start = last = (pts[i], pts[i + 1])
            i += 2
        elif verb == "L":
            end = (pts[i], pts[i + 1])
            cur.append(("L", last, end))
            last = end
            i += 2
        elif verb == "C":
            c1 = (pts[i], pts[i + 1])
            c2 = (pts[i + 2], pts[i + 3])
            end = (pts[i + 4], pts[i + 5])
            cur.append(("C", last, c1, c2, end))
            last = end
            i += 6
        elif verb == "Z":
            if last != start:
                cur.append(("L", last, start))
            if cur:
                subs.append((cur, True))
                cur = []
            last = start
    if cur:
        subs.append((cur, False))
    if not subs and path.verbs and path.verbs[0] == "M" and len(pts) >= 2:
        return [([("L", (pts[0], pts[1]), (pts[0], pts[1]))], False)]
    return subs


def _curve_bounds(seg: _Seg) -> list[tuple[float, float]]:
    _, p, c1, c2, q = seg
    xs = _cubic_extrema(p[0], c1[0], c2[0], q[0])
    ys = _cubic_extrema(p[1], c1[1], c2[1], q[1])
    return [(min(xs), min(ys)), (max(xs), max(ys))]


def _join_points(a: tuple[float, float], v: tuple[float, float],
                 b: tuple[float, float], hw: float) -> list[tuple[float, float]]:
    """Miter tips at vertex v, or nothing when the join bevels.

    A bevelled join never reaches past the segment offset corners, which the
    per-segment rectangles already cover, so returning nothing is correct there.
    """
    d0x, d0y = v[0] - a[0], v[1] - a[1]
    d1x, d1y = b[0] - v[0], b[1] - v[1]
    l0 = (d0x * d0x + d0y * d0y) ** 0.5
    l1 = (d1x * d1x + d1y * d1y) ** 0.5
    if l0 < 1e-12 or l1 < 1e-12:
        return []
    d0x, d0y = d0x / l0, d0y / l0
    d1x, d1y = d1x / l1, d1y / l1
    n0 = (-d0y, d0x)
    n1 = (-d1y, d1x)
    cross = d0x * d1y - d0y * d1x
    if abs(cross) < 1e-12:
        return []  # collinear: no join extension
    # Only the outside of the turn extends beyond the stroked segments.
    side = -1.0 if cross > 0 else 1.0
    p0 = (v[0] + side * hw * n0[0], v[1] + side * hw * n0[1])
    p1 = (v[0] + side * hw * n1[0], v[1] + side * hw * n1[1])
    # solve p0 + s*d0 == p1 + t*d1
    s = ((p1[0] - p0[0]) * d1y - (p1[1] - p0[1]) * d1x) / cross
    m = (p0[0] + s * d0x, p0[1] + s * d0y)
    dist = ((m[0] - v[0]) ** 2 + (m[1] - v[1]) ** 2) ** 0.5
    return [] if dist / hw > MITER_LIMIT else [m]


def _path_points(path: geom.Path) -> list[tuple[float, float]]:
    """Ink points of one path in its own space, so that a caller can rotate them."""
    subs = _subpaths(path)
    if not subs:
        return []
    hw = (path.stroke.width / 2.0) if path.stroke is not None else 0.0
    pts: list[tuple[float, float]] = []
    for sub, closed in subs:
        for seg in sub:
            if seg[0] == "C":
                bounds = _curve_bounds(seg)
                if hw == 0.0:
                    pts.extend(bounds)
                else:
                    # Curves get an isotropic half-width, which is EXACT for the
                    # circular arcs our symbols use and conservative otherwise.
                    (bx0, by0), (bx1, by1) = bounds
                    pts.extend([(bx0 - hw, by0 - hw), (bx1 + hw, by1 + hw)])
                continue
            p, q = seg[1], seg[2]
            if hw == 0.0:
                pts.extend([p, q])
                continue
            dx, dy = q[0] - p[0], q[1] - p[1]
            ln = (dx * dx + dy * dy) ** 0.5
            if ln < 1e-12:
                # a zero-length segment paints nothing under a butt cap
                pts.append(p)
                continue
            nx, ny = -dy / ln * hw, dx / ln * hw
            pts.extend([(p[0] + nx, p[1] + ny), (p[0] - nx, p[1] - ny),
                        (q[0] + nx, q[1] + ny), (q[0] - nx, q[1] - ny)])
        if hw > 0.0:
            # Miter tips only where two straight segments meet: a curve join in
            # our content is tangent-continuous, and the isotropic half-width
            # above already covers its endpoints.
            # A repeated vertex leaves the surrounding segments joined.
            edges = [seg for seg in sub if seg[0] != "L" or seg[1] != seg[2]]
            for idx in range(0 if closed else 1, len(edges)):
                a, b = edges[idx - 1], edges[idx]
                if a[0] == "L" and b[0] == "L":
                    pts.extend(_join_points(a[1], a[2], b[2], hw))
    return pts


def path_ink(path: geom.Path) -> InkBox:
    """Ink extent of one path in its own coordinate space."""
    return _box(_path_points(path))


def _glyph_run_points(run: geom.GlyphRun, font_bytes: bytes, *,
                      outline: bool = False) -> list[tuple[float, float]]:
    """Ink points of each glyph in the run's own space, so that a caller can rotate them.

    ``outline`` gives points on the outline in place of the box corners. Only rotated text
    needs it: a rotated box is larger than the box of the rotated glyph.
    """
    if not run.glyphs:
        return []
    scale = run.size / font_metrics(font_bytes).upem
    pts: list[tuple[float, float]] = []
    for gid, gx, gy in run.glyphs:
        if outline:
            for ox, oy in glyph_outline(font_bytes, gid):
                pts.append((gx + ox * scale, gy - oy * scale))
            continue
        bounds = glyph_bounds(font_bytes, gid)
        if bounds is None:
            continue
        bx0, by0, bx1, by1 = bounds
        x0, x1 = gx + bx0 * scale, gx + bx1 * scale
        y0, y1 = gy - by1 * scale, gy - by0 * scale
        pts.extend([(x0, y0), (x1, y0), (x0, y1), (x1, y1)])
    return pts


def glyph_run_ink(run: geom.GlyphRun, font_bytes: bytes) -> InkBox:
    """Ink extent of a shaped IR run in its own coordinate space."""
    return _box(_glyph_run_points(run, font_bytes))


def corners(t: geom.Transform, box: InkBox) -> tuple[tuple[float, float], ...]:
    return tuple(_apply(t, x, y) for x, y in (
        (box.x0, box.y0), (box.x1, box.y0), (box.x1, box.y1), (box.x0, box.y1)))


def text_boxes(root: geom.Group, faces: FaceSet) -> Iterator[tuple[str, tuple[tuple[float, float], ...]]]:
    """Each text run's string and the corners of its ink on the page."""
    for item, t, _, _ in _placed_items(root):
        if isinstance(item, geom.GlyphRun):
            box = glyph_run_ink(item, faces.at(item.weight))
            if not box.is_empty:
                yield item.text, corners(t, box)


def text_past_page(doc: geom.Document, faces: FaceSet) -> str:
    """What reaches farthest past the edge of the page: "the legend", or a text."""
    far, name, legend = 1e-9, "", set()
    for item, t, _, _ in _placed_items(doc.root):
        if isinstance(item, geom.Group) and item.role == "legend":
            legend.update(map(id, geom._glyph_runs(item)))
        elif isinstance(item, geom.GlyphRun) and item.glyphs:
            past = max(max(-x, x - doc.width_pt, -y, y - doc.height_pt)
                       for x, y in corners(t, glyph_run_ink(item, faces.at(item.weight))))
            if past > far:
                far, name = past, "the legend" if id(item) in legend else f"the text {item.text!r}"
    return name


def _markers_points(markers: geom.Markers, symbols: dict[str, geom.Symbol]) -> list[tuple[float, float]]:
    sym = symbols.get(markers.symbol_id)
    if sym is None or not markers.positions:
        return []
    local = _path_points(sym.path)
    if not local:
        return []
    return [(px + lx, py + ly) for px, py in markers.positions
            for lx, ly in local]


def group_ink_points(group: geom.Group, symbols: dict[str, geom.Symbol]) -> list[tuple[float, float]]:
    """Ink-boundary points of the paths and markers directly in ``group``, in its own space."""
    points: list[tuple[float, float]] = []
    for pos, item in group.items:
        if isinstance(item, geom.Markers):
            local = _markers_points(item, symbols)
        elif isinstance(item, geom.Path):
            local = _path_points(item)
        else:
            continue
        points += [(pos.x + x, pos.y + y) for x, y in local]
    return points


def document_ink(doc: geom.Document, *,
                 faces: FaceSet | None = None) -> InkBox:
    """Ink extent in page pt, bounded by the clips used during export."""
    if doc.faces and faces is None:
        raise ValueError(
            "document ink needs the resolved custom FaceSet for "
            f"{face_requirement(doc.faces)}"
        )
    active_faces = inter_faces() if faces is None else faces
    return _drawing_ink(doc, active_faces)


def mark_ink(doc: geom.Document) -> InkBox:
    """Measure mark subtrees without text. Value labels may sit outside a panel."""
    return _drawing_ink(doc, None, marks_only=True)


def _drawing_ink(
    doc: geom.Document, faces: FaceSet | None, *, marks_only: bool = False,
) -> InkBox:
    symbols = {s.id: s for s in doc.symbols}
    box = EMPTY
    for node, t, in_mark, clips in _placed_items(doc.root):
        if marks_only and not in_mark:
            continue
        if isinstance(node, geom.GlyphRun) and faces is not None:
            rotated = abs(t.b) > 1e-9 or abs(t.c) > 1e-9
            local = _glyph_run_points(node, faces.at(node.weight), outline=rotated)
        elif isinstance(node, geom.Path):
            local = _path_points(node)
        elif isinstance(node, geom.Image):
            local = [(0.0, 0.0), (node.w, node.h)]
        elif isinstance(node, geom.Markers):
            local = _markers_points(node, symbols)
        else:
            continue
        # Transform the points first. Rotating a bounding box inflates the ink.
        if local:
            extent = _box([_apply(t, x, y) for x, y in local])
            # Clearance checks need the uncut mark, page checks the visible ink.
            if not marks_only:
                for r, transform in clips:
                    clip = _box([_apply(transform, x, y) for x in (r.x, r.x + r.w)
                                 for y in (r.y, r.y + r.h)])
                    extent = InkBox(max(extent.x0, clip.x0), max(extent.y0, clip.y0),
                                    min(extent.x1, clip.x1), min(extent.y1, clip.y1))
            if extent.x0 <= extent.x1 and extent.y0 <= extent.y1:  # else fully cropped
                box = box.union(extent)
    return box


def polygons_have_gap(
    first: tuple[tuple[float, float], ...],
    second: tuple[tuple[float, float], ...],
    gap: float,
) -> bool:
    """Whether two rectangles, at any angle, have a separating projection of ``gap``."""
    axes: list[tuple[float, float]] = []
    for polygon in (first, second):
        for index in range(2):
            x0, y0 = polygon[index]
            x1, y1 = polygon[(index + 1) % len(polygon)]
            dx, dy = x1 - x0, y1 - y0
            length = math.hypot(dx, dy)
            if length > 0.0:
                axes.append((-dy / length, dx / length))
    for ax, ay in axes:
        first_projection = [x * ax + y * ay for x, y in first]
        second_projection = [x * ax + y * ay for x, y in second]
        separation = max(
            min(second_projection) - max(first_projection),
            min(first_projection) - max(second_projection),
        )
        if separation >= gap:
            return True
    return False


def panel_clip(doc: geom.Document) -> geom.Rect | None:
    """The first panel clip in page points, if present."""
    for node, t, _, _ in _placed_items(doc.root):
        if isinstance(node, geom.Group) and node.role == "panel" and node.clip is not None:
            clip = node.clip
            x0, y0 = _apply(t, clip.x, clip.y)
            x1, y1 = _apply(t, clip.x + clip.w, clip.y + clip.h)
            return geom.Rect(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0))
    return None


def panel_overflow(doc: geom.Document) -> tuple[float, float, float, float]:
    """How far mark ink escapes the panel clip on each side (left, top, right,
    bottom), in pt. Zero on a side means that side is contained.

    Escaping ink is not merely close to the edge: the panel clip cuts it, so the
    mark renders sliced. No panel or no marks -> no overflow.
    """
    panel = panel_clip(doc)
    if panel is None:
        return (0.0, 0.0, 0.0, 0.0)
    box = mark_ink(doc)
    if box.is_empty:
        return (0.0, 0.0, 0.0, 0.0)
    return box.overflow(panel.x, panel.y, panel.x + panel.w, panel.y + panel.h)


def page_overflow(doc: geom.Document, *, faces: FaceSet | None = None) -> tuple[float, float, float, float]:
    """How far ink escapes the page on each side (left, top, right, bottom)."""
    return document_ink(doc, faces=faces).overflow(
        0.0, 0.0, doc.width_pt, doc.height_pt)
