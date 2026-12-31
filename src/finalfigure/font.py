"""Portable custom-font authoring, loading, and resolved-text auditing."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
import unicodedata

from finalfigure import geom
from finalfigure.export.pdfwriter import glyph_text
from finalfigure.fonts import (
    FaceSet,
    inter_faces,
    load_validated_face,
)
from finalfigure.spec.datasource import _resolve_under_root, resource_under_root
from finalfigure.spec.nodes import FontFace, check_font_faces

_BIDI_FORMAT_CLASSES = frozenset(
    {"LRE", "RLE", "LRO", "RLO", "PDF", "LRI", "RLI", "FSI", "PDI"}
)


def font_face(
    path: str | Path,
    *,
    weight: int | None = None,
    family: str | None = None,
    root: str | Path | None = None,
) -> FontFace:
    """Author one verified static face with a root-relative resource path."""
    relative, resolved = resource_under_root(path, root, label="FontFace")
    validated = load_validated_face(
        resolved,
        family=family,
        weight=weight,
    )
    return FontFace(
        family=validated.family,
        weight=validated.weight,
        path=relative,
        sha256=validated.raw_sha256,
    )


def load_faces(declarations: Sequence[FontFace], root: Path) -> FaceSet:
    """Read one font family, checking that each file has not changed."""
    if not declarations:
        return inter_faces()
    check_font_faces(declarations)
    validated = []
    for face in declarations:
        path = _resolve_under_root(root, face.path, label="FontFace")
        validated.append(
            load_validated_face(
                path,
                expected_sha256=face.sha256,
                family=face.family,
                weight=face.weight,
            )
        )
    if len({face.ps_name for face in validated}) != len(validated):
        raise ValueError(
            "custom font faces must have unique PostScript names; repair the "
            "static font instances"
        )
    return FaceSet(
        validated[0].family, {face.weight: face for face in sorted(validated, key=lambda face: face.weight)},
    )


def face_refs(declarations: Sequence[FontFace]) -> tuple[geom.FaceRef, ...]:
    return tuple(
        geom.FaceRef(face.family, face.weight, face.sha256.lower())
        for face in declarations
    )


def audit_custom_text(doc: geom.Document, faces: FaceSet) -> None:
    """Check packaged glyph coverage and the additional custom-text rules."""
    glyph_for_scalar: dict[tuple[int, int], int] = {}
    for run in geom._glyph_runs(doc.root):
        if faces.family is None:
            missing = "".join(dict.fromkeys(chars for gid, chars in glyph_text(run) if gid == 0))
            if missing:
                advice = ("Only category names on the y axis can have a line break" if "\n" in missing
                          else "Use font() to draw this figure in a font that does")
                raise ValueError(
                    f"Inter weight {run.weight} produced .notdef for text {run.text!r}: it has no glyph "
                    f"for {missing!r}. {advice}"
                )
            continue
        for char in run.text:
            bidi = unicodedata.bidirectional(char)
            if bidi in {"R", "AL"} or bidi in _BIDI_FORMAT_CLASSES:
                raise ValueError(
                    f"custom font family {faces.family!r} cannot resolve text "
                    f"{run.text!r}: RTL or bidi-format codepoint U+{ord(char):04X} "
                    "is not supported"
                )
        for glyph_id, scalar in glyph_text(run):
            if glyph_id == 0:
                raise ValueError(
                    f"custom font family {faces.family!r} weight {run.weight} "
                    f"produced .notdef for text {run.text!r}"
                )
            if len(scalar) != 1:
                raise ValueError(
                    f"custom font family {faces.family!r} produced cluster "
                    f"{scalar!r} instead of one Unicode scalar for text {run.text!r}"
                )
            codepoint = ord(scalar)
            key = (run.weight, codepoint)
            prior = glyph_for_scalar.setdefault(key, glyph_id)
            if prior != glyph_id:
                raise ValueError(
                    f"custom font family {faces.family!r} weight {run.weight} "
                    f"maps U+{codepoint:04X} to glyphs {prior} and {glyph_id}"
                )
