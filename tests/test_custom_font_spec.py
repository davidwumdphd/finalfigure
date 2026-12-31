"""Public custom-font spec, builder, resolve, and replay-audit contract."""

from __future__ import annotations

from pathlib import Path

import finalfigure as ff
import pytest

from _fontfactory import build_test_font
from finalfigure import geom, ink
from finalfigure.font import audit_custom_text, load_faces
from finalfigure.fonts import FaceSet, ValidatedFace
from _compare import plot_rect
from finalfigure.resolve import ResolveError
from finalfigure.spec import nodes
from finalfigure.spec.validate import SpecValueError


def _write_faces(root: Path) -> tuple[Path, Path]:
    font_dir = root / "fonts"
    font_dir.mkdir()
    regular = font_dir / "regular.ttf"
    bold = font_dir / "bold.ttf"
    regular.write_bytes(build_test_font(width=820))
    bold.write_bytes(
        build_test_font(
            weight=700,
            width=860,
            ps_name="TestSans-Bold",
        )
    )
    return regular, bold


def _scatter() -> ff.FigureBuilder:
    return (
        ff.Figure(
            {"x": (0.0, 1.0, 2.0), "y": (1.0, 2.0, 3.0)},
            id="custom-font-scatter",
        )
        .size(300.0, 200.0, "pt")
        .add(ff.point(), x="x", y="y")
    )


def test_font_face_builder_replacement_and_saved_spec_round_trip(
    tmp_path: Path,
) -> None:
    regular_path, bold_path = _write_faces(tmp_path)
    regular = ff.font_face(regular_path, root=tmp_path)
    bold = ff.font_face("fonts/bold.ttf", root=tmp_path)
    assert regular == ff.FontFace(
        family="Test Sans",
        weight=400,
        path="fonts/regular.ttf",
        sha256=regular.sha256,
    )
    assert bold.weight == 700

    builder = _scatter().font(bold, regular)
    payload = builder.to_json()
    assert payload["fonts"] == [
        {
            "family": bold.family,
            "weight": bold.weight,
            "path": bold.path,
            "sha256": bold.sha256,
        },
        {
            "family": regular.family,
            "weight": regular.weight,
            "path": regular.path,
            "sha256": regular.sha256,
        },
    ]
    assert nodes.to_json(nodes.from_json(payload)) == payload
    assert "fonts" not in _scatter().to_json()
    assert builder.font(regular).spec().fonts == [regular]

    saved = builder.save(tmp_path / "saved")
    assert ff.FigureBuilder.load(saved).to_json() == payload


def test_builder_rejects_nonportable_and_incoherent_face_sets(
    tmp_path: Path,
) -> None:
    regular_path, bold_path = _write_faces(tmp_path)
    regular = ff.font_face(regular_path, root=tmp_path)
    bold = ff.font_face(bold_path, root=tmp_path)
    with pytest.raises(ValueError, match="at least one"):
        _scatter().font()
    with pytest.raises(ValueError, match="regular weight 400"):
        _scatter().font(bold)
    with pytest.raises(ValueError, match="one family"):
        _scatter().font(regular, bold.clone(family="Other Sans"))
    with pytest.raises(ValueError, match="weights must be unique"):
        _scatter().font(regular, bold.clone(weight=400))
    with pytest.raises(ValueError, match="unique raw sha256"):
        _scatter().font(regular, bold.clone(sha256=regular.sha256))
    with pytest.raises(ValueError, match="portable relative path"):
        regular.clone(path="../regular.ttf")
    with pytest.raises(ValueError, match="must stay within resource root"):
        ff.font_face(regular_path, root=tmp_path / "other")


@pytest.mark.parametrize(
    ("field", "value", "path"),
    [
        ("family", "sans-serif", r"\$.fonts\[0\].family"),
        ("weight", 0, r"\$.fonts\[0\].weight"),
        ("path", "../face.ttf", r"\$.fonts\[0\].path"),
        ("sha256", "abc", r"\$.fonts\[0\].sha256"),
    ],
)
def test_saved_wire_rejects_invalid_face_fields_at_pinned_paths(
    tmp_path: Path,
    field: str,
    value: object,
    path: str,
) -> None:
    regular_path, _bold_path = _write_faces(tmp_path)
    payload = _scatter().font(regular_path, root=tmp_path).to_json()
    payload["fonts"][0][field] = value
    with pytest.raises(SpecValueError, match=path):
        nodes.from_json(payload)


def test_saved_wire_rejects_cross_face_relationships(tmp_path: Path) -> None:
    regular_path, bold_path = _write_faces(tmp_path)
    payload = _scatter().font(
        regular_path, bold_path, root=tmp_path
    ).to_json()
    cases = [
        (
            [payload["fonts"][0], {**payload["fonts"][1], "family": "Other Sans"}],
            r"\$.fonts\[1\].family",
        ),
        (
            [payload["fonts"][0], {**payload["fonts"][1], "weight": 400}],
            r"\$.fonts\[1\].weight",
        ),
        (
            [{**payload["fonts"][1]}],
            r"\$.fonts: .* must include a regular weight 400",
        ),
    ]
    for fonts, message in cases:
        malformed = {**payload, "fonts": fonts}
        with pytest.raises(SpecValueError, match=message):
            nodes.from_json(malformed)


def test_custom_font_changes_automatic_layout_and_attaches_face_refs(
    tmp_path: Path,
) -> None:
    regular_path, _bold_path = _write_faces(tmp_path)
    custom = _scatter().font(regular_path, root=tmp_path)
    custom_doc = custom.resolve(root=tmp_path)
    default_doc = _scatter().resolve(root=tmp_path)
    assert plot_rect(custom_doc) != plot_rect(default_doc)
    assert custom_doc.faces == (
        geom.FaceRef(
            "Test Sans",
            400,
            custom.spec().fonts[0].sha256,
        ),
    )
    faces = load_faces(custom.spec().fonts, tmp_path)
    assert not ink.document_ink(custom_doc, faces=faces).is_empty
    with pytest.raises(ValueError, match="resolved custom FaceSet"):
        ink.document_ink(custom_doc)


def test_custom_font_hash_mismatch_is_a_named_resolve_stage(
    tmp_path: Path,
) -> None:
    regular_path, _bold_path = _write_faces(tmp_path)
    custom = _scatter().font(regular_path, root=tmp_path)
    regular_path.write_bytes(build_test_font(width=700))
    with pytest.raises(ResolveError, match="loading fonts"):
        custom.resolve(root=tmp_path)


def _audit_document(*runs: geom.GlyphRun) -> geom.Document:
    return geom.Document(
        100.0,
        50.0,
        geom.Group(
            role="root",
            id="root",
            items=tuple((geom.Pos(0.0, 0.0), run) for run in runs),
        ),
    )


def _run(
    text: str,
    *,
    glyph_id: int = 1,
) -> geom.GlyphRun:
    encoded = text.encode("utf-8")
    return geom.GlyphRun(
        font_id="axis",
        size=10.0,
        glyphs=((glyph_id, 0.0, 0.0),),
        text=text,
        byte_ranges=((0, len(encoded)),),
    )


def test_custom_text_audit_rejects_nonportable_replay_shapes() -> None:
    faces = FaceSet(
        "Test Sans", {400: ValidatedFace("Test Sans", 400, "TestSans-Regular", "", build_test_font())},
    )
    audit_custom_text(_audit_document(_run("A")), faces)
    invalid = [
        (_audit_document(_run("A", glyph_id=0)), "notdef"),
        (_audit_document(_run("א")), "RTL or bidi-format"),
        (_audit_document(_run("A0")), "instead of one Unicode scalar"),
        (_audit_document(_run("A", glyph_id=1), _run("A", glyph_id=2)), "glyphs 1 and 2"),
    ]
    for document, message in invalid:
        with pytest.raises(ValueError, match=message):
            audit_custom_text(document, faces)
