"""Opt-in checks on a resolved drawing: its type sizes, overlapping text, and trimmed marks."""

from __future__ import annotations

import math
from collections.abc import Sequence
from itertools import combinations

from finalfigure.fonts import FaceSet, face_requirement, inter_faces
from finalfigure.geom import Document, GlyphRun, Group, Image, _apply, _placed_items
from finalfigure.ink import group_ink_points, polygons_have_gap, text_boxes

# Text may touch or graze its neighbor by this much without counting as an overlap.
_OVERLAP_PT = 0.5
# Coordinates read back from an SVG carry three decimals.
_ROUNDING_PT = 0.01


def _odd_sizes(doc: Document, allowed: Sequence[float]) -> list[str]:
    odd: dict[float, str] = {}
    for item, t, _, _ in _placed_items(doc.root):
        if isinstance(item, GlyphRun):
            size = round(item.size * math.sqrt(abs(t.a * t.d - t.b * t.c)), 3)
            if all(abs(size - known) > _ROUNDING_PT for known in allowed):
                odd.setdefault(size, item.text)
    listed = ", ".join(f"{size:g}" for size in sorted(set(allowed)))
    return [f"type size {size:g} ({text!r}) is not one of {listed}" for size, text in sorted(odd.items())]


def _overlapping_text(doc: Document, faces: FaceSet) -> list[str]:
    return [
        f"text {a!r} overlaps {b!r}"
        for (a, first), (b, second) in combinations(text_boxes(doc.root, faces), 2)
        if not polygons_have_gap(first, second, -_OVERLAP_PT)
    ]


def _trimmed_marks(doc: Document) -> list[str]:
    symbols = {symbol.id: symbol for symbol in doc.symbols}
    trimmed = []
    for group, t, in_mark, clips in _placed_items(doc.root):
        if not (isinstance(group, Group) and in_mark and clips):
            continue
        ink = [_apply(t, x, y) for x, y in group_ink_points(group, symbols)]
        for rect, outer in clips:
            # Measure along the clip's own sides, which may be rotated on the page.
            det = outer.a * outer.d - outer.b * outer.c
            past = 0.0
            for x, y in ink:
                dx, dy = x - outer.e, y - outer.f
                u = (outer.d * dx - outer.c * dy) / det
                v = (outer.a * dy - outer.b * dx) / det
                past = max(past, rect.x - u, u - rect.x - rect.w, rect.y - v, v - rect.y - rect.h)
            past *= math.sqrt(abs(det))
            if past > _ROUNDING_PT:
                trimmed.append(f"mark {group.id!r} is trimmed: it runs {past:.1f}pt past its plot area")
    return trimmed


def _coarse_images(doc: Document, least: float) -> list[str]:
    coarse = []
    for item, t, _, _ in _placed_items(doc.root):
        if isinstance(item, Image):
            dpi = item.cols / (item.w * math.sqrt(abs(t.a * t.d - t.b * t.c)) / 72.0)
            if dpi < least - 0.5:
                coarse.append(f"an image has {dpi:.0f} pixels per inch, fewer than {least:g}; print it "
                              f"at most {item.cols / least:.2f} in wide, or use one with more pixels")
    return coarse


def check(
    doc: Document,
    *,
    type_sizes: Sequence[float] = (),
    overlaps: bool = False,
    trimmed: bool = False,
    image_dpi: float = 0.0,
    faces: FaceSet | None = None,
) -> None:
    """Raise one error that lists everything the requested checks find wrong with ``doc``.

    ``type_sizes`` lists the only sizes text may have, in points at the drawing's own
    size. ``overlaps`` finds text on top of other text, and ``trimmed`` finds marks cut off at
    the edge of their plot area. ``image_dpi`` is the fewest pixels per inch a picture may have, which journals often set at 300.
    """
    if doc.faces and faces is None:
        raise ValueError(f"checks need the resolved custom FaceSet for {face_requirement(doc.faces)}")
    found = _odd_sizes(doc, type_sizes) if type_sizes else []
    if overlaps:
        found += _overlapping_text(doc, faces or inter_faces())
    if trimmed:
        found += _trimmed_marks(doc)
    if image_dpi:
        found += _coarse_images(doc, image_dpi)
    if found:
        raise ValueError("\n".join(found))
