"""Private static-font validation and deterministic canonicalization."""

from __future__ import annotations

import hashlib
import io
from pathlib import Path
import re
import subprocess
import sys

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.DefaultTable import DefaultTable
import pytest

from _fontfactory import build_test_font, mutate_test_font
from finalfigure.font import font_face, load_faces
from finalfigure.fonts import (
    load_validated_face,
    validate_font_bytes,
)
from finalfigure.spec.nodes import FontFace
from finalfigure.text import shape


def _add_raw_table(font: TTFont, tag: str) -> None:
    table = DefaultTable(tag)
    table.data = b"test"
    font[tag] = table


def test_factory_and_canonicalization_are_repeatable() -> None:
    for cff in (False, True):
        first = build_test_font(cff=cff, ligature=True, positioning=True)
        second = build_test_font(cff=cff, ligature=True, positioning=True)
        assert first == second
        a = validate_font_bytes(first, source="repeat.otf")
        b = validate_font_bytes(second, source="repeat.otf")
        assert a == b
        font = TTFont(io.BytesIO(a.canonical_bytes))
        assert font["head"].created == 3660681600
        assert font["head"].modified == 3660681600


def test_infers_family_weight_and_postscript_name_with_overrides() -> None:
    raw = build_test_font(
        family="Factory Sans",
        weight=700,
        ps_name="Factory Sans Bold!",
    )
    inferred = validate_font_bytes(raw, source="bold.ttf")
    assert inferred.family == "Factory Sans"
    assert inferred.weight == 700
    assert inferred.ps_name == "FactorySansBold"
    assert inferred.raw_sha256 == hashlib.sha256(raw).hexdigest()

    overridden = validate_font_bytes(
        raw,
        source="bold.ttf",
        family="Override Sans",
        weight=650,
    )
    assert overridden.family == "Override Sans"
    assert overridden.weight == 650


def test_name_selection_prefers_windows_english_typographic_family() -> None:
    def names(font: TTFont) -> None:
        table = font["name"]
        table.setName("French Family", 16, 3, 1, 0x40C)
        table.setName("Preferred Family", 16, 3, 1, 0x409)

    raw = mutate_test_font(build_test_font(), names)
    face = validate_font_bytes(raw, source="names.ttf")
    assert face.family == "Preferred Family"


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (b"ttcf" + b"x" * 20, "TTC collections"),
        (b"wOF2" + b"x" * 20, "WOFF and WOFF2"),
        (b"not a font", "cannot parse static font"),
    ],
)
def test_rejects_unsupported_containers_and_invalid_files(
    raw: bytes,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        validate_font_bytes(raw, source="bad.font")


@pytest.mark.parametrize("tag", ["cmap", "OS/2"])
def test_rejects_missing_required_tables(tag: str) -> None:
    raw = mutate_test_font(build_test_font(), lambda font: font.__delitem__(tag))
    with pytest.raises(ValueError, match=rf"missing required {re.escape(tag)} table"):
        validate_font_bytes(raw, source=f"missing-{tag}.ttf")


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda font: setattr(font["OS/2"], "version", 1), "version"),
        (lambda font: setattr(font["OS/2"], "sTypoAscender", 0), "sTypoAscender"),
        (lambda font: setattr(font["OS/2"], "sxHeight", 0), "sxHeight"),
        (lambda font: setattr(font["OS/2"], "sCapHeight", 0), "sCapHeight"),
    ],
)
def test_rejects_invalid_os2_metrics(mutation, message: str) -> None:
    raw = mutate_test_font(build_test_font(), mutation)
    with pytest.raises(ValueError, match=message):
        validate_font_bytes(raw, source="metrics.ttf")


def test_rejects_variable_and_cff2_tables_before_using_them() -> None:
    for tag, message in (("fvar", "variable fonts"), ("CFF2", "CFF2")):
        raw = mutate_test_font(
            build_test_font(),
            lambda font, tag=tag: _add_raw_table(font, tag),
        )
        with pytest.raises(ValueError, match=message):
            validate_font_bytes(raw, source=f"{tag}.ttf")


def test_rejects_missing_outline_notdef_probe_and_zero_advance() -> None:
    no_outline = mutate_test_font(
        build_test_font(),
        lambda font: font.__delitem__("glyf"),
    )
    with pytest.raises(ValueError, match="exactly one usable glyf or CFF"):
        validate_font_bytes(no_outline, source="outline.ttf")

    def notdef_cmap(font: TTFont) -> None:
        for table in font["cmap"].tables:
            if table.isUnicode():
                table.cmap = {32: "space"}

    all_notdef = mutate_test_font(build_test_font(), notdef_cmap)
    with pytest.raises(ValueError, match="maps entirely to .notdef"):
        validate_font_bytes(all_notdef, source="notdef.ttf")

    def zero_width(font: TTFont) -> None:
        font["hmtx"].metrics = {
            glyph: (0, lsb)
            for glyph, (_advance, lsb) in font["hmtx"].metrics.items()
        }

    zero_advance = mutate_test_font(build_test_font(), zero_width)
    with pytest.raises(ValueError, match="non-positive advance"):
        validate_font_bytes(zero_advance, source="zero.ttf")


def test_canonicalization_drops_substitution_and_keeps_positioning() -> None:
    raw = build_test_font(ligature=True, positioning=True)

    def extra_substitution_tables(font: TTFont) -> None:
        for tag in ("morx", "mort", "Silf", "Sill", "Glat", "Gloc"):
            _add_raw_table(font, tag)

    raw = mutate_test_font(raw, extra_substitution_tables)
    assert len(shape(raw, "fi").glyphs) == 1
    face = validate_font_bytes(raw, source="features.ttf")
    canonical = TTFont(io.BytesIO(face.canonical_bytes))
    assert all(
        tag not in canonical
        for tag in ("GSUB", "morx", "mort", "Silf", "Sill", "Glat", "Gloc")
    )
    assert "GPOS" in canonical
    assert len(shape(face.canonical_bytes, "fi").glyphs) == 2
    assert shape(face.canonical_bytes, "A0").advance < 1200.0


def test_family_postscript_weight_and_hash_errors_name_the_source() -> None:
    raw = build_test_font(ps_name=None)
    with pytest.raises(ValueError, match=r"missing-ps.ttf.*name ID 6"):
        validate_font_bytes(raw, source="missing-ps.ttf")

    non_ascii_ps = mutate_test_font(
        build_test_font(),
        lambda font: font["name"].setName("测试", 6, 3, 1, 0x409),
    )
    with pytest.raises(ValueError, match="empty after sanitization"):
        validate_font_bytes(non_ascii_ps, source="bad-ps.ttf")

    for family in ("sans-serif", "Bad  Family", "9Bad"):
        with pytest.raises(ValueError, match="CSS-safe"):
            validate_font_bytes(
                build_test_font(),
                source="family.ttf",
                family=family,
            )
    with pytest.raises(ValueError, match=r"hash.ttf.*sha256 mismatch"):
        validate_font_bytes(
            build_test_font(),
            source="hash.ttf",
            expected_sha256="0" * 64,
        )


@pytest.mark.parametrize("weight", [True, 0, 1001])
def test_a_font_weight_out_of_range_is_refused(weight: int, tmp_path: Path) -> None:
    (tmp_path / "face.ttf").write_bytes(build_test_font())
    with pytest.raises(ValueError, match="weight"):
        font_face("face.ttf", weight=weight, root=tmp_path)


def test_load_and_fresh_process_canonical_hash_match(tmp_path: Path) -> None:
    path = tmp_path / "face.ttf"
    raw = build_test_font(ligature=True, positioning=True)
    path.write_bytes(raw)
    expected = hashlib.sha256(raw).hexdigest()
    loaded = load_validated_face(path, expected_sha256=expected)
    local_hash = hashlib.sha256(loaded.canonical_bytes).hexdigest()
    code = (
        "import hashlib,pathlib,sys;"
        "from finalfigure.fonts import load_validated_face;"
        "face=load_validated_face(pathlib.Path(sys.argv[1]),expected_sha256=sys.argv[2]);"
        "print(hashlib.sha256(face.canonical_bytes).hexdigest())"
    )
    child_hash = subprocess.check_output(
        [sys.executable, "-c", code, str(path), expected],
        text=True,
    ).strip()
    assert child_hash == local_hash


def test_loading_sorts_faces_and_rejects_a_shared_postscript_name(tmp_path: Path) -> None:
    def declare(ps_name: str) -> tuple[FontFace, ...]:
        (tmp_path / "bold.ttf").write_bytes(build_test_font(weight=700, ps_name=ps_name))
        (tmp_path / "regular.ttf").write_bytes(build_test_font())
        return tuple(font_face(name, root=tmp_path) for name in ("bold.ttf", "regular.ttf"))

    faces = load_faces(declare("TestSans-Bold"), tmp_path)
    assert faces.weights() == (400, 700)
    assert faces.ps_name(700) == "TestSans-Bold"
    with pytest.raises(ValueError, match="unique PostScript names"):
        load_faces(declare(faces.ps_name(400)), tmp_path)
