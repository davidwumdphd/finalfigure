"""Every Python example in the guides runs, and every figure it makes can be drawn."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from _fontfactory import build_test_font
from PIL import Image

import finalfigure as ff
from finalfigure.geom import Document
from finalfigure.spec.builder import ComposeBuilder, FigureBuilder, PageBuilder

REPO = Path(__file__).resolve().parent.parent
GUIDES = [REPO / "README.md", *(REPO / "docs" / f"{name}.md" for name in (
    "annotations", "charts", "export", "pages", "styling")),
    *sorted((REPO / "src/finalfigure/skill/guides").glob("*.md"))]


@pytest.mark.parametrize("guide", GUIDES, ids=lambda guide: guide.stem)
def test_guide_examples_draw(
    guide: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    # What the text around the examples says the reader already has.
    (tmp_path / "fonts").mkdir()
    for name, weight in (("Regular", 400), ("Bold", 700)):
        (tmp_path / "fonts" / f"SourceSans-{name}.ttf").write_bytes(
            build_test_font(family="Source Sans", weight=weight, ps_name=f"SourceSans-{name}"))
    for name in ("cells", "blot"):
        Image.new("L", (400, 300)).save(tmp_path / f"{name}.png")
    names: dict[str, object] = {
        "plot": ff.Figure({"x": [1, 2], "y": [1, 2]}).add(ff.point(), x="x", y="y"),
    }
    drawn: list[object] = []
    for block in re.findall(r"^```python\n(.*?)^```", guide.read_text(encoding="utf-8"), re.S | re.M):
        exec(block, names)  # noqa: S102 - our own guides
        for value in names.values():
            is_plot = isinstance(value, FigureBuilder) and value.spec().layers
            if (is_plot or isinstance(value, (PageBuilder, ComposeBuilder, Document))) and not any(
                value is done for done in drawn
            ):
                assert ff.to_svg(value).startswith("<svg")
                drawn.append(value)
    assert drawn
