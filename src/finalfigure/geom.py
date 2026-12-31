"""The finished drawing: groups, text, paths and markers at fixed positions.

A position is relative to the parent group, in points, y down. Items paint in list order,
and only groups have transforms. Numbers are rounded to 3 decimals when saved, not before.
"""

import hashlib
from collections.abc import Iterator
from dataclasses import asdict, astuple, dataclass, field
from typing import Literal, Union

SCHEMA_VERSION = 3

Role = Literal[
    "panel",
    "axis",
    "legend",
    "title",
    "mark",
    "annotation",
    "byline",
    "figure",
    "root",
]


@dataclass(frozen=True, slots=True)
class Pos:
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class Transform:
    """Affine 2x3, y-down pt. Defaults to identity."""

    a: float = 1.0
    b: float = 0.0
    c: float = 0.0
    d: float = 1.0
    e: float = 0.0
    f: float = 0.0


def _compose(outer: Transform, inner: Transform) -> Transform:
    return Transform(
        outer.a * inner.a + outer.c * inner.b,
        outer.b * inner.a + outer.d * inner.b,
        outer.a * inner.c + outer.c * inner.d,
        outer.b * inner.c + outer.d * inner.d,
        outer.a * inner.e + outer.c * inner.f + outer.e,
        outer.b * inner.e + outer.d * inner.f + outer.f,
    )


def _apply(t: Transform, x: float, y: float) -> tuple[float, float]:
    return (t.a * x + t.c * y + t.e, t.b * x + t.d * y + t.f)


@dataclass(frozen=True, slots=True)
class Rect:
    x: float
    y: float
    w: float
    h: float


@dataclass(frozen=True, slots=True)
class RGB:
    r: float
    g: float
    b: float


@dataclass(frozen=True, slots=True)
class Stroke:
    color: RGB
    width: float = 1.0
    # Dash pattern (alternating on/off lengths in pt, e.g. (4.0, 3.0)). Empty
    # (default) is a solid stroke and is OMITTED from to_json, so every existing
    # stroke serializes byte-identically.
    dash: tuple[float, ...] = ()
    # Stroke alpha in [0,1]. None (default) is opaque and OMITTED from
    # to_json, so every existing stroke stays byte-identical. The fill twin is
    # Path.fill_opacity.
    opacity: float | None = None


@dataclass(frozen=True, slots=True)
class GlyphRun:
    """A positioned, shaped run. glyphs are (gid, x, y) in pt, RELATIVE to the
    run's pos; x_offset already folded into x. font_id keys an embedded font;
    size is the type size in pt. text + byte_ranges carry the ToUnicode source.
    """

    font_id: str
    size: float
    glyphs: tuple[tuple[int, float, float], ...]
    text: str
    byte_ranges: tuple[tuple[int, int], ...]
    fill: RGB = RGB(0.0, 0.0, 0.0)
    # Explicit face weight. The default is omitted from IR3 JSON so all existing
    # regular-only documents stay byte-identical.
    weight: int = 400
    # Export-only stable key (e.g. a direct label's placement key). Deliberately NOT
    # in _glyphrun_json: it rides through to the SVG exporter as data-key
    # without entering IR3.
    key: str | None = None
    # Export-only anchor-relative placement used by the review editor to turn the
    # first drag of a greedily placed label into an absolute pin without a jump.
    # Normal exports omit these values and _glyphrun_json ignores them.
    drag_dx: float | None = None
    drag_dy: float | None = None
    # Export-only review identity for the installed annotation editor. annotation_id
    # is the authored stable id; anchor_x/anchor_y is the mark position the placement
    # solver ran against; translatable says the shared sidecar can record a move for
    # this item. Like key/drag_dx above, _glyphrun_json ignores them so IR3 and every
    # normal export stay byte-identical.
    annotation_id: str | None = None
    # Page review routing. Kept separate from annotation_id so one Figure uses the
    # same semantic sidecar keys standalone and when placed on a Page.
    child_id: str | None = None
    anchor_x: float | None = None
    anchor_y: float | None = None
    translatable: bool = False


@dataclass(frozen=True, slots=True)
class Path:
    """Verb list ('M','L','C','Z') with a flat points buffer (x,y pairs in pt,
    relative to pos). 'M'/'L' consume 1 point, 'C' consumes 3, 'Z' consumes 0.
    fill_opacity is an optional fill alpha in [0,1]; None (default) is opaque and
    omitted from to_json (fill-less and opaque paths serialize without it).
    """

    verbs: tuple[str, ...]
    points: tuple[float, ...]
    fill: RGB | None = None
    stroke: Stroke | None = None
    fill_opacity: float | None = None


@dataclass(frozen=True, slots=True)
class Markers:
    """define-once/instance-many: symbol_id keys a symbol table; positions are
    (x, y) pt pairs relative to pos. keys is an optional parallel tuple of per-point stable keys;
    None (default) adds nothing to the JSON or SVG."""

    symbol_id: str
    positions: tuple[tuple[float, float], ...]
    keys: tuple[str, ...] | None = None
    # Whole-marker (group-level point) alpha in [0,1].
    # None (default) is opaque and OMITTED from to_json -> byte-identical. Applied
    # per marker (SVG use opacity; PDF multiplies into the symbol's paint
    # alpha), so the shared Symbol def is not duplicated per alpha variant.
    opacity: float | None = None


@dataclass(frozen=True, slots=True)
class Image:
    """A PNG or JPEG file of ``cols`` by ``rows`` pixels, drawn ``w`` by ``h`` points."""

    data: bytes = field(repr=False)
    format: Literal["png", "jpeg"]
    cols: int
    rows: int
    w: float
    h: float


Item = Union["Group", GlyphRun, Path, Markers, Image]


@dataclass(frozen=True, slots=True)
class Group:
    """A transform/clip container. role + stable id are mandatory metadata that
    the exporters surface as SVG data attributes (PDF marked content is not
    emitted). items is the ordered child display list as (pos, Item) pairs."""

    role: Role
    id: str
    items: tuple[tuple[Pos, Item], ...] = ()
    transform: Transform = field(default_factory=Transform)
    clip: Rect | None = None


def _placed_items(
    node: Item, transform: Transform = Transform(), in_mark: bool = False,
    clips: tuple[tuple[Rect, Transform], ...] = (),
) -> Iterator[tuple[Item, Transform, bool, tuple[tuple[Rect, Transform], ...]]]:
    """Walk in paint order with each item's page transform, mark ancestry and clips."""
    if not isinstance(node, Group):
        yield node, transform, in_mark, clips
        return
    t = _compose(transform, node.transform or Transform())
    in_mark = (in_mark or node.role == "mark") and node.role != "edge"
    if node.clip is not None:
        clips += ((node.clip, t),)
    yield node, t, in_mark, clips
    for pos, item in node.items:
        child = Transform(t.a, t.b, t.c, t.d, *_apply(t, pos.x, pos.y))
        yield from _placed_items(item, child, in_mark, clips)


def _glyph_runs(group: Group) -> Iterator[GlyphRun]:
    for _, child in group.items:
        if isinstance(child, Group):
            yield from _glyph_runs(child)
        elif isinstance(child, GlyphRun):
            yield child


@dataclass(frozen=True, slots=True)
class Symbol:
    """A reusable symbol definition for the Markers table: a Path drawn at the
    symbol's local origin, instanced at each Markers position."""

    id: str
    path: Path


@dataclass(frozen=True, slots=True)
class FaceRef:
    """External font identity required to replay a resolved custom-font IR."""

    family: str
    weight: int
    sha256: str


@dataclass(frozen=True, slots=True)
class Document:
    """The whole resolved figure: a fixed physical page size in pt plus the root
    group's display list and the symbol table."""

    width_pt: float
    height_pt: float
    root: Group
    symbols: tuple[Symbol, ...] = ()
    faces: tuple[FaceRef, ...] = ()
    version: int = SCHEMA_VERSION

    def to_json(self) -> dict:
        """Deterministic, schema-stable dict. Coordinates rounded to 3 decimals
        HERE only; bounds never serialized. Key order is fixed by construction.
        """
        out = {
            "version": self.version,
            "width_pt": _r(self.width_pt),
            "height_pt": _r(self.height_pt),
            "symbols": [_symbol_json(s) for s in self.symbols],
            "root": _group_json(self.root),
        }
        if self.faces:
            out["faces"] = [asdict(face) for face in sorted(self.faces, key=lambda f: (f.family, f.weight))]
        return out


def _r(v: float) -> float:
    """Round to 3 decimals at serialization, normalizing -0.0 to 0.0."""
    out = round(v, 3)
    return 0.0 if out == 0.0 else out


def _numbers_json(value: RGB | Pos | Rect | Transform) -> list[float]:
    return [_r(number) for number in astuple(value)]


def _stroke_json(s: Stroke) -> dict:
    out: dict = {"color": _numbers_json(s.color), "width": _r(s.width)}
    if s.dash:
        out["dash"] = [_r(v) for v in s.dash]
    if s.opacity is not None:
        out["opacity"] = _r(s.opacity)
    return out


def _path_json(p: Path) -> dict:
    out: dict = {
        "type": "path",
        "verbs": list(p.verbs),
        "points": [_r(v) for v in p.points],
    }
    if p.fill is not None:
        out["fill"] = _numbers_json(p.fill)
    if p.fill_opacity is not None:
        out["fill_opacity"] = _r(p.fill_opacity)
    if p.stroke is not None:
        out["stroke"] = _stroke_json(p.stroke)
    return out


def _glyphrun_json(g: GlyphRun) -> dict:
    out = {
        "type": "glyphrun",
        "font_id": g.font_id,
        "size": _r(g.size),
        "glyphs": [[gid, _r(x), _r(y)] for gid, x, y in g.glyphs],
        "text": g.text,
        "byte_ranges": [[s, e] for s, e in g.byte_ranges],
        "fill": _numbers_json(g.fill),
    }
    if g.weight != 400:
        out["weight"] = g.weight
    return out


def _markers_json(m: Markers) -> dict:
    out: dict = {
        "type": "markers",
        "symbol_id": m.symbol_id,
        "positions": [[_r(x), _r(y)] for x, y in m.positions],
    }
    if m.keys is not None:
        out["keys"] = list(m.keys)
    if m.opacity is not None:
        out["opacity"] = _r(m.opacity)
    return out


def _symbol_json(s: Symbol) -> dict:
    return {"id": s.id, "path": _path_json(s.path)}


def _item_json(item: Item) -> dict:
    if isinstance(item, Group):
        return _group_json(item)
    if isinstance(item, GlyphRun):
        return _glyphrun_json(item)
    if isinstance(item, Path):
        return _path_json(item)
    if isinstance(item, Markers):
        return _markers_json(item)
    if isinstance(item, Image):
        return {"type": "image", "sha256": hashlib.sha256(item.data).hexdigest(), "size": [_r(item.w), _r(item.h)]}
    raise TypeError(f"unknown IR3 item: {type(item).__name__}")


def _group_json(g: Group) -> dict:
    out: dict = {
        "type": "group",
        "role": g.role,
        "id": g.id,
        "transform": _numbers_json(g.transform),
    }
    if g.clip is not None:
        out["clip"] = _numbers_json(g.clip)
    out["items"] = [
        {"pos": _numbers_json(pos), "item": _item_json(item)}
        for pos, item in g.items
    ]
    return out
