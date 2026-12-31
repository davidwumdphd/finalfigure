"""Pinned HarfBuzz segment properties for deterministic LTR shaping."""

from __future__ import annotations

import os
import subprocess
import sys
from xml.etree import ElementTree

import pytest
import uharfbuzz as hb

import finalfigure as ff
from finalfigure.fonts import inter_static
from finalfigure.resolve import ResolveError
from finalfigure.text import shape


def _public_signature(value: str) -> tuple:
    run = shape(inter_static(), value)
    return run.glyphs, run.advances, run.byte_ranges


def _manual_signature(value: str) -> tuple:
    face = hb.Face(inter_static())
    font = hb.Font(face)
    buffer = hb.Buffer()
    buffer.add_str(value)
    buffer.guess_segment_properties()
    buffer.direction = "ltr"
    buffer.language = "en"
    hb.shape(font, buffer, {"kern": True, "liga": True})

    pen_x = 0.0
    glyphs = []
    advances = []
    for info, position in zip(
        buffer.glyph_infos, buffer.glyph_positions, strict=True
    ):
        glyphs.append(
            (info.codepoint, pen_x + position.x_offset, position.y_offset)
        )
        advances.append(float(position.x_advance))
        pen_x += position.x_advance
    return tuple(glyphs), tuple(advances)


def test_ltr_contract_keeps_byte_ranges_monotonic_for_rtl_codepoints() -> None:
    _glyphs, _advances, ranges = _public_signature("אבג")
    assert ranges == ((0, 2), (2, 4), (4, 6))


def _plot(title: str) -> ff.Figure:
    return (
        ff.Figure({"x": [1.0, 2.0], "y": [3.0, 4.0]})
        .add(ff.point(), x="x", y="y")
        .guide(axis="x", title=title)
    )


def test_combining_mark_preserves_ink_and_exports_each_character_once() -> None:
    text = "x\u0304"
    glyphs, advances, ranges = _public_signature(text)
    assert (glyphs, advances) == _manual_signature(text)
    assert ranges == ((0, 1), (1, 3))
    svg = ElementTree.fromstring(_plot(text).to_svg())
    # The accent is a text of its own, beside its letter's.
    written = [node for node in svg.iter() if node.get("data-text") == text or node.get("data-accent")]
    assert "".join("".join(node.itertext()) for node in written) == text


def test_missing_packaged_glyphs_fail_before_export() -> None:
    with pytest.raises(ResolveError) as exc:
        _plot("測試").resolve()
    assert "Inter weight 400 produced .notdef" in str(exc.value.__cause__)


def test_shape_is_locale_environment_independent() -> None:
    code = (
        "import json; from finalfigure.fonts import inter_static; "
        "from finalfigure.text import shape; r=shape(inter_static(),'F1 (Δ ± α)'); "
        "print(json.dumps([r.glyphs,r.advances,r.byte_ranges],separators=(',',':')))"
    )

    def run(language: str) -> bytes:
        environment = dict(os.environ)
        environment["LANG"] = language
        environment["LC_ALL"] = language
        return subprocess.run(
            [sys.executable, "-c", code],
            check=True,
            capture_output=True,
            env=environment,
        ).stdout

    assert run("C") == run("tr_TR.UTF-8")
