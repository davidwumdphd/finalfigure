"""Custom-face SVG, PDF, PNG, HTML, web, and fresh-process export coverage."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree

import finalfigure as ff
import pypdf

from _fontfactory import build_test_font


def _write_text_faces(root: Path, *, cff: bool = False) -> tuple[Path, Path]:
    font_dir = root / "fonts"
    font_dir.mkdir()
    regular = font_dir / "regular.otf" if cff else font_dir / "regular.ttf"
    bold = font_dir / "bold.ttf"
    regular.write_bytes(build_test_font(cff=cff, width=760))
    bold.write_bytes(
        build_test_font(
            weight=700,
            width=820,
            ps_name="TestSans-Bold",
        )
    )
    return regular, bold


def _text_figure(
    root: Path,
    *,
    cff: bool = False,
    include_bold: bool = True,
) -> ff.FigureBuilder:
    regular, bold = _write_text_faces(root, cff=cff)
    declared = [ff.font_face(regular, root=root)]
    if include_bold:
        declared.append(ff.font_face(bold, root=root))
    builder = (
        ff.Figure({"dummy": (1.0,)}, id="custom-font-export")
        .font(*declared)
        .size(180.0, 90.0, "pt")
        .add(
            ff.text(content="A0", weight=400),
            x=ff.val(0.3),
            y=ff.val(0.5),
        )
    )
    if include_bold:
        builder = builder.add(
            ff.text(content="fi", weight=700),
            x=ff.val(0.7),
            y=ff.val(0.5),
        )
    return (
        builder.scale(
            x=ff.linear(domain=[0.0, 1.0], ticks=[], tick_labels=[]),
            y=ff.linear(domain=[0.0, 1.0], ticks=[], tick_labels=[]),
        )
        .frame(10.0, 10.0, 10.0, 10.0)
        .guide(axis="none", title="")
    )


def test_svg_pdf_html_and_web_embed_the_declared_family_and_weights(
    tmp_path: Path,
) -> None:
    figure = _text_figure(tmp_path)
    svg = figure.to_svg(root=tmp_path)
    ElementTree.fromstring(svg)
    assert svg.count("@font-face{") == 2
    assert svg.count('font-family:"Test Sans"') == 2
    assert "font-weight:400" in svg
    assert "font-weight:700" in svg
    assert "Inter" not in svg
    assert figure.to_svg(root=tmp_path) == svg

    pdf = figure.to_pdf(root=tmp_path)
    assert figure.to_pdf(root=tmp_path) == pdf
    reader = pypdf.PdfReader(io.BytesIO(pdf))
    assert "A0" in reader.pages[0].extract_text()
    assert "fi" in reader.pages[0].extract_text()

    png = figure.to_png(root=tmp_path)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert figure.to_png(root=tmp_path) == png

    html = figure.to_html(root=tmp_path)
    assert figure.to_html(root=tmp_path) == html
    assert svg in html


def test_cff_pdf_uses_fontfile3(tmp_path: Path) -> None:
    figure = _text_figure(tmp_path, cff=True, include_bold=False)
    pdf = figure.to_pdf(root=tmp_path)
    assert b"/FontFile3" in pdf
    assert b"/FontFile2" not in pdf
    reader = pypdf.PdfReader(io.BytesIO(pdf))
    assert "A0" in reader.pages[0].extract_text()
    assert figure.to_png(root=tmp_path).startswith(b"\x89PNG\r\n\x1a\n")


def test_custom_exports_match_in_a_fresh_process(tmp_path: Path) -> None:
    figure = _text_figure(tmp_path)
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(
        json.dumps(figure.to_json(), sort_keys=True),
        encoding="utf-8",
    )

    def hashes() -> dict[str, str]:
        return {
            "svg": hashlib.sha256(figure.to_svg(root=tmp_path).encode()).hexdigest(),
            "pdf": hashlib.sha256(figure.to_pdf(root=tmp_path)).hexdigest(),
            "png": hashlib.sha256(figure.to_png(root=tmp_path)).hexdigest(),
            "html": hashlib.sha256(figure.to_html(root=tmp_path).encode()).hexdigest(),
        }

    code = (
        "import hashlib,json,sys;"
        "from pathlib import Path;"
        "from finalfigure.spec.builder import FigureBuilder;"
        "b=FigureBuilder.load(sys.argv[1]);r=Path(sys.argv[2]);"
        "print(json.dumps({'svg':hashlib.sha256(b.to_svg(root=r).encode()).hexdigest(),"
        "'pdf':hashlib.sha256(b.to_pdf(root=r)).hexdigest(),"
        "'png':hashlib.sha256(b.to_png(root=r)).hexdigest(),"
        "'html':hashlib.sha256(b.to_html(root=r).encode()).hexdigest()},sort_keys=True))"
    )
    child = json.loads(
        subprocess.check_output(
            [sys.executable, "-c", code, str(spec_path), str(tmp_path)],
            text=True,
        )
    )
    assert child == hashes()
