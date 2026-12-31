"""Analytic ink extent: the geometry the containment checks are built on.

These pin the direction-aware stroke model. The isotropic half-width envelope
that `_visual_pad` uses is too coarse for a clearance guard (it rejects figures
that fit), so the cases below assert that an axis-aligned butt-capped stroke does
not claim ink along its own direction.
"""

import importlib
import io
import math

import pytest
from fontTools.misc.transform import Transform
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

from finalfigure import geom, ink
from finalfigure.fonts import inter_static

# `finalfigure.text` is shadowed by the public ff.text callable;
# these tests need the MODULE.
text = importlib.import_module("finalfigure.text")


def _ink(path: geom.Path) -> ink.InkBox:
    return ink._box(ink._path_points(path))


def _stroke(width: float) -> geom.Stroke:
    return geom.Stroke(color=geom.RGB(0.0, 0.0, 0.0), width=width)


def _line(x0: float, y0: float, x1: float, y1: float, width: float) -> geom.Path:
    return geom.Path(verbs=("M", "L"), points=(x0, y0, x1, y1), stroke=_stroke(width))


def test_horizontal_butt_stroke_claims_no_ink_along_its_direction() -> None:
    box = _ink(_line(10.0, 50.0, 90.0, 50.0, 2.0))
    # butt caps: x ends exactly at the endpoints, y spreads by half the width
    assert box.x0 == pytest.approx(10.0)
    assert box.x1 == pytest.approx(90.0)
    assert box.y0 == pytest.approx(49.0)
    assert box.y1 == pytest.approx(51.0)


def test_vertical_butt_stroke_spreads_only_in_x() -> None:
    box = _ink(_line(30.0, 5.0, 30.0, 75.0, 3.0))
    assert box.x0 == pytest.approx(28.5)
    assert box.x1 == pytest.approx(31.5)
    assert box.y0 == pytest.approx(5.0)
    assert box.y1 == pytest.approx(75.0)


def test_diagonal_stroke_spreads_by_the_perpendicular_offset() -> None:
    # 45 degrees: the perpendicular half-width projects to hw/sqrt(2) on each axis
    box = _ink(_line(0.0, 0.0, 10.0, 10.0, 2.0))
    off = 1.0 / math.sqrt(2.0)
    assert box.x0 == pytest.approx(-off)
    assert box.x1 == pytest.approx(10.0 + off)


def test_unstroked_filled_path_has_no_stroke_padding() -> None:
    p = geom.Path(verbs=("M", "L", "L", "Z"), points=(0.0, 0.0, 4.0, 0.0, 4.0, 6.0),
                  fill=geom.RGB(0.0, 0.0, 0.0))
    box = _ink(p)
    assert (box.x0, box.y0, box.x1, box.y1) == (0.0, 0.0, 4.0, 6.0)


def test_miter_join_extends_past_the_vertex_and_bevels_past_the_limit() -> None:
    def chevron(half_height: float) -> geom.Path:
        return geom.Path(verbs=("M", "L", "L"), stroke=_stroke(2.0),
                         points=(0.0, half_height, 10.0, 0.0, 0.0, -half_height))

    # The miter runs 1/sin(half angle) half-widths past the tip: 2.2 here, then 10.
    assert _ink(chevron(5.0)).x1 == pytest.approx(10.0 + math.sqrt(5.0))
    # Bevelled: only the offset corner, half-width * |normal.x|.
    assert _ink(chevron(1.0)).x1 == pytest.approx(10.0 + 1.0 / math.sqrt(101.0))


def test_repeated_vertex_preserves_miter() -> None:
    path = geom.Path(("M", "L", "L", "L"), (10, 25, 20, 20, 20, 20, 10, 15),
                     stroke=_stroke(4))
    assert _ink(path).x1 == pytest.approx(20 + 2 * math.sqrt(5))


@pytest.mark.parametrize("dy", [0.5, -0.5])
def test_short_legs_only_miter_outside_the_turn(dy: float) -> None:
    path = geom.Path(("M", "L", "L"), (19, 20 + dy, 20, 20, 19, 20 - dy),
                     stroke=_stroke(4))
    box = _ink(path)
    assert box.x0 == pytest.approx(19 - 2 / math.sqrt(5))
    assert box.x1 == pytest.approx(20 + 2 * math.sqrt(5))


def test_coincident_ends_only_join_on_explicit_close() -> None:
    vertices = (20, 20, 25, 25, 25, 15, 20, 20)
    verbs = ("M", "L", "L", "L")
    open_path = geom.Path(verbs, vertices, stroke=_stroke(4))
    closed = geom.Path((*verbs, "Z"), vertices, stroke=_stroke(4))
    assert _ink(open_path).x0 == pytest.approx(20 - math.sqrt(2))
    assert _ink(closed).x0 == pytest.approx(20 - 2 * math.sqrt(2))


def test_cubic_uses_true_curve_bounds_not_the_control_hull() -> None:
    # Control points reach x=10 but the curve itself peaks at 7.5.
    curve = geom.Path(verbs=("M", "C"),
                      points=(0.0, 0.0, 10.0, 0.0, 10.0, 10.0, 0.0, 10.0))
    box = _ink(curve)
    assert box.x1 == pytest.approx(7.5)
    assert box.x1 < 10.0


def test_empty_path_does_not_inflate_bounds() -> None:
    empty = _ink(geom.Path(verbs=(), points=()))
    box = empty.union(ink.InkBox(2.0, 3.0, 6.0, 8.0))
    assert (box.x0, box.y0, box.x1, box.y1) == (2.0, 3.0, 6.0, 8.0)


def test_markers_ink_uses_the_symbol_outline_at_every_position() -> None:
    sym = geom.Symbol(id="dot", path=geom.Path(
        verbs=("M", "L", "L", "L", "Z"),
        points=(-2.0, -2.0, 2.0, -2.0, 2.0, 2.0, -2.0, 2.0),
        stroke=_stroke(1.0)))
    m = geom.Markers(symbol_id="dot", positions=((10.0, 10.0), (50.0, 30.0)))
    box = ink._box(ink._markers_points(m, {"dot": sym}))
    # square half-extent 2 + half the 1pt outline
    assert box.x0 == pytest.approx(7.5)
    assert box.y0 == pytest.approx(7.5)
    assert box.x1 == pytest.approx(52.5)
    assert box.y1 == pytest.approx(32.5)


def _run(gid: int, size: float = 100.0) -> geom.GlyphRun:
    return geom.GlyphRun(font_id="f", size=size, glyphs=((gid, 0.0, 0.0),),
                         text="x", byte_ranges=((0, 1),))


def _rotated_doc(run: geom.GlyphRun, degrees: float) -> geom.Document:
    a = math.radians(degrees)
    cos, sin = math.cos(a), math.sin(a)
    g = geom.Group(role="axis", id="g",
                   transform=geom.Transform(cos, -sin, sin, cos, 200.0, 200.0),
                   items=((geom.Pos(0.0, 0.0), run),))
    root = geom.Group(role="root", id="root", items=((geom.Pos(0.0, 0.0), g),))
    return geom.Document(width_pt=400.0, height_pt=400.0, root=root)


@pytest.mark.parametrize(
    ("name", "degrees"),
    [("G", 0.0), ("C", 30.0), ("D", 90.0), ("e", 60.0), ("o", 45.0), ("s", 30.0)],
)
def test_glyph_outline_tracks_the_true_curve_under_rotation(name: str,
                                                            degrees: float) -> None:
    """The bug this exists to catch is invisible axis-aligned.

    TrueType packs a run of off-curve points into one qCurveTo with the on-curve
    points BETWEEN them implied as midpoints. Curving every control straight to the
    final on-curve point leaves the axis-aligned bbox intact, because the on-curve
    points still bound it, while cutting the corner everywhere else. So a 0-degree
    check passes and a rotated glyph under-measures by up to 0.55pt at 9.33pt type.

    fontTools' own BoundsPen behind a TransformPen is the oracle: exact curve
    bounds in the rotated frame, computed by code we do not share.
    """
    fb = inter_static(400)
    tt = TTFont(io.BytesIO(fb))
    gid = tt.getGlyphOrder().index(name)
    rot = Transform().rotate(math.radians(degrees))

    bp = BoundsPen(tt.getGlyphSet())
    tt.getGlyphSet()[name].draw(TransformPen(bp, rot))
    assert bp.bounds is not None
    tx0, ty0, tx1, ty1 = bp.bounds

    pts = [rot.transformPoint(p) for p in text.glyph_outline(fb, gid)]
    assert pts
    ox0, oy0 = min(p[0] for p in pts), min(p[1] for p in pts)
    ox1, oy1 = max(p[0] for p in pts), max(p[1] for p in pts)

    # Sampling a curve can only fall INSIDE it, so a few font units of shortfall is
    # the flattening error. 20 units is ~0.09pt at 9.33pt type; the qCurveTo bug
    # produced 120.
    tol = 20.0
    assert ox0 - tx0 <= tol and oy0 - ty0 <= tol
    assert tx1 - ox1 <= tol and ty1 - oy1 <= tol
    # and never outside the true curve at all
    assert ox0 >= tx0 - 1e-6 and oy0 >= ty0 - 1e-6
    assert ox1 <= tx1 + 1e-6 and oy1 <= ty1 + 1e-6


def test_rotated_run_bounds_the_outline_not_the_rotated_box() -> None:
    """Bounding a glyph then rotating the box inflates it by the box's own diagonal.
    Rotating the outline first is both tighter and correct; at 45 degrees on 100pt
    type the difference is several pt."""
    fb = inter_static(400)
    gid = TTFont(io.BytesIO(fb)).getGlyphOrder().index("A")
    doc = _rotated_doc(_run(gid), 45.0)
    tight = ink.document_ink(doc)

    # the same document measured the naive way: bound each glyph, then rotate
    a = math.radians(45.0)
    cos, sin = math.cos(a), math.sin(a)
    corners = ink._glyph_run_points(_run(gid), fb, outline=False)
    xs = [200.0 + cos * x + sin * y for x, y in corners]
    ys = [200.0 - sin * x + cos * y for x, y in corners]

    assert tight.x0 >= min(xs) - 1e-9
    assert tight.x1 <= max(xs) + 1e-9
    assert tight.y0 >= min(ys) - 1e-9
    assert tight.y1 <= max(ys) + 1e-9
    assert (max(xs) - min(xs)) - (tight.x1 - tight.x0) > 1.0
