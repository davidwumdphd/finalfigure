"""Public resolve and export surface for publication pages."""

from __future__ import annotations

from pathlib import Path

import finalfigure as ff


def _page() -> ff.PageBuilder:
    child = ff.Figure(
        {"id": ["a", "b", "c"], "x": [0.0, 1.0, 2.0], "y": [1.0, 2.0, 1.5]},
        id="panel",
    ).add(ff.point(fill="#2563eb"), key="id", x="x", y="y")
    return ff.page(
        size=(240.0, 180.0),
        unit="pt",
        margins=10.0,
        labels="A",
        id="public-page",
    ).row([child], widths=[200.0], height=140.0, unit="pt")


def test_page_exports_match_saved_files(tmp_path: Path) -> None:
    page = _page()

    svg = page.to_svg()
    pdf = page.to_pdf()
    png = page.to_png(dpi=144.0)
    html = page.to_html()

    assert svg.startswith('<svg xmlns="http://www.w3.org/2000/svg"')
    assert 'width="240pt" height="180pt"' in svg
    assert 'id="fig/panel"' in svg
    assert 'id="panel-label/panel"' in svg
    assert "data-ff-" not in svg
    assert pdf.startswith(b"%PDF")
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert html.startswith("<!doctype html>")
    assert svg in html

    expected = {".svg": svg.encode(), ".pdf": pdf, ".png": png, ".html": html.encode()}
    for suffix, payload in expected.items():
        output = tmp_path / f"page{suffix}"
        kwargs = {"dpi": 144.0} if suffix == ".png" else {}
        assert page.savefig(output, **kwargs) == output
        assert output.read_bytes() == payload
