"""Optional deterministic PNG export through exact glyph outlines."""

from __future__ import annotations

import io
import math
import re
import struct

import pypdf
import pytest
from PIL import Image

import finalfigure as ff
from finalfigure.export import raster
from finalfigure.geom import Document, Group, _glyph_runs


def _plot() -> ff.FigureBuilder:
    return ff.Figure(
        {
            "x": [1.0, 2.0, 3.0],
            "y": [0.25, 0.75, 0.5],
            "series": ["A", "A", "B"],
        },
        id="png-smoke",
    ).add(ff.point(), x="x", y="y", color="series")


def _dimensions(png: bytes) -> tuple[int, int]:
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    return struct.unpack(">II", png[16:24])


def test_png_is_deterministic_and_uses_physical_dpi() -> None:
    plot = _plot()

    first = plot.to_png()
    second = plot.to_png()
    at_72_dpi = plot.to_png(dpi=72.0)

    assert first == second
    assert _dimensions(first) == (936, 648)
    assert _dimensions(at_72_dpi) == (468, 324)
    with Image.open(io.BytesIO(first)) as image:
        assert image.mode == "RGBA"
        assert image.getpixel((0, 0))[3] == 0


def test_out_of_domain_points_clip_at_the_panel_in_vector_and_raster_exports() -> None:
    scale = ff.linear(domain=[0., 1.], ticks=[], tick_labels=[])
    plot = (
        ff.Figure({"x": [-2., -0.005, 0.25], "y": [0.5] * 3})
        .size(200., 100., "pt").frame(40., 40., 30., 30.)
        .add(ff.point(r=2, stroke_width=0), x="x", y="y").scale(x=scale, y=scale)
        .guide(axis="none").guide(grid="none").guide(legend="none")
    )
    assert Image.open(io.BytesIO(plot.to_png(dpi=72))).getbbox() == (40, 48, 72, 52)
    assert b"40 30 120 40 re\nW\nn" in plot.to_pdf()


@pytest.mark.parametrize("dpi", [0.0, math.nan, True, "144"])
def test_png_rejects_invalid_dpi(dpi: object) -> None:
    with pytest.raises(ValueError, match="dpi must be a positive finite number"):
        _plot().to_png(dpi=dpi)  # type: ignore[arg-type]


def test_png_rejects_excessive_raster_dimensions() -> None:
    doc = Document(1_000.0, 1_000.0, Group(role="root", id="root"))

    with pytest.raises(ValueError, match="lower dpi"):
        raster._pixel_dimensions(doc, 10_000.0)


def test_png_missing_extra_has_an_actionable_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing(_name: str) -> object:
        raise ModuleNotFoundError("No module named 'resvg_py'", name="resvg_py")

    monkeypatch.setattr(raster, "import_module", missing)

    with pytest.raises(RuntimeError, match=r"finalfigure\[png\]"):
        raster._load_resvg()


@pytest.mark.parametrize("dpi", (72.0, 144.0, 300.0))
def test_png_records_its_printed_size(dpi: float) -> None:
    plot = _plot()
    png = plot.to_png(dpi=dpi)
    with Image.open(io.BytesIO(png)) as image:
        image.verify()
    with Image.open(io.BytesIO(png)) as image:
        assert image.info["dpi"] == pytest.approx((dpi, dpi), abs=0.02)
        assert image.width / image.info["dpi"][0] == pytest.approx(6.5, abs=0.001)


def test_a_panel_name_with_a_space_keeps_its_points() -> None:
    def composed(name: str) -> ff.ComposeBuilder:
        panel = ff.Figure({"x": [1, 2], "y": [1, 2]}, id=name).add(ff.point(), x="x", y="y")
        return ff.compose([[panel.guide(axis="none").guide(grid="none")]])

    assert composed("Panel A").to_png() == composed("Panel-A").to_png() == composed("5%20A").to_png()
    assert composed("Panel A").to_pdf() == composed("Panel-A").to_pdf()


def test_a_clipped_panel_stays_out_of_its_neighbour() -> None:
    def panel(name: str) -> ff.FigureBuilder:
        scale = ff.linear(domain=[0, 1], ticks=[], tick_labels=[])
        return (ff.Figure({"x": [0.5], "y": [0.5]}, id=name).size(100, 100, "pt").frame(10, 10, 10, 10)
                .add(ff.point(), x="x", y="y").scale(x=scale, y=scale).guide(axis="none"))

    wide = panel("left").add(ff.text(content="LEAK", dx=50, fill="#ff0000"), x=1, y=0.5).page_overflow("clip")
    figure = ff.compose([[wide, panel("right")]], gutter=0)
    with Image.open(io.BytesIO(figure.to_png())) as image:
        assert (255, 0, 0) not in {color[:3] for _, color in image.getcolors(image.width * image.height)}
    assert b"0 0 100 100 re\nW\nn" in figure.to_pdf()


def test_a_line_of_no_width_is_not_drawn_in_pdf() -> None:
    def commands(width: float) -> list[str]:
        figure = ff.Figure({"x": [1, 2], "y": [1, 2]}).add(ff.line(width=width), x="x", y="y")
        page = pypdf.PdfReader(io.BytesIO(figure.guide(axis="none").guide(grid="none").to_pdf())).pages[0]
        return page.get_contents().get_data().decode().split("\n")

    assert "S" in commands(1)
    assert "S" not in commands(0)


def test_an_accent_the_font_must_place_sits_above_its_letter() -> None:
    title = "X\u0304"
    figure = ff.Figure({"x": [1, 2], "y": [1, 2]}).add(ff.point(), x="x", y="y").guide(axis="x", title=title)
    run, = (run for run in _glyph_runs(figure.resolve().root) if run.text == title)
    letter, accent = (y for _, _, y in run.glyphs)
    assert accent < letter == 0  # y points down, so this is also its place in SVG and PNG
    # A browser misplaces it unless it is a text of its own.
    assert re.search(r'<text [^>]*data-accent="1"><tspan [^>]*>\u0304</tspan></text>', figure.to_svg())
    page = pypdf.PdfReader(io.BytesIO(figure.to_pdf())).pages[0].get_contents().get_data().decode()
    assert f"{-accent:f} Ts" in page  # y points up
