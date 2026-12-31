"""Publication presets expand to physical sizes without scaling figure styling."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from pypdf import PdfReader

from _marks_cases import _items
import finalfigure as ff
from finalfigure import geom
from finalfigure.annotation_overrides import write_annotation_position
from _compare import mark_centroids
from finalfigure.figureserver import RequestError
from finalfigure.reviewserver import ReviewSession
from finalfigure.resolve.pipeline import ResolveError
from finalfigure.spec.builder import load_spec


def _plot(figure_id: str = "publication-plot") -> ff.Figure:
    return (
        ff.Figure({"key": ["a", "b"], "label": ["Alpha", "Beta"],
                   "x": [0.25, 0.65], "y": [0.3, 0.6]}, id=figure_id)
        .size(3.25, 3)
        .add(ff.line(width=1.2), key="key", x="x", y="y")
        .add(ff.point(r=2), key="key", x="x", y="y")
        .scale(x=ff.linear(domain=[0, 1], ticks=[0, 0.5, 1], tick_labels=["0", ".5", "1"]),
               y=ff.linear(domain=[0, 1], ticks=[0, 0.5, 1], tick_labels=["0", ".5", "1"]))
        .frame(left=35, right=15, top=20, bottom=35)
        .guide(axis="x", title="Horizontal")
        .guide(axis="y", title="Vertical")
        .annotate(ff.direct_labels(id="labels", text="label", from_layer=1))
        .annotation_overrides("annotations.json" if figure_id == "publication-plot" else f"{figure_id}.json")
        .style(label_size_pt=7, tick_label_size_pt=6, title_size_pt=8)
    )


def _style_signature(doc: geom.Document) -> tuple:
    runs = sorted((item.text, item.size, item.weight) for item in _items(doc.root, geom.GlyphRun))
    widths = sorted({item.stroke.width for item in _items(doc.root, geom.Path) if item.stroke})
    return runs, widths


@pytest.mark.parametrize("width,width_pt,height,height_pt", [
    ("full-width", 468, "third-height", 216),
    ("half-width", 234, "two-thirds-height", 432),
    ("two-thirds-width", 312, "full-height", 648),
    ("third-width", 156, "half-height", 324),
])
def test_figure_presets_expand_to_exact_pdf_points(
    tmp_path: Path, width: str, width_pt: float, height: str, height_pt: float,
) -> None:
    figure = _plot().size(width, height)
    assert figure.spec().size.width_pt() == width_pt
    assert figure.spec().size.height_pt() == height_pt
    assert figure.to_json()["size"] == {"w": float(width_pt), "h": float(height_pt), "unit": "pt"}
    page = PdfReader(io.BytesIO(ff.to_pdf(figure, root=tmp_path))).pages[0]
    assert float(page.mediabox.width) == width_pt
    assert float(page.mediabox.height) == height_pt


def test_page_presets_tile_the_letter_usable_width_without_hidden_gutters(tmp_path: Path) -> None:
    page = ff.page(size="letter", margins=1).row(
        [_plot("left"), _plot("right")], widths=["third-width", "two-thirds-width"],
        height="third-height",
    )
    cells = page.spec().rows[0].cells
    assert sum(cell.figure.size.width_pt() for cell in cells) == 6.5 * 72
    assert {cell.figure.size.height_pt() for cell in cells} == {216}
    assert page.spec().rows[0].gap_pt == 0
    ff.resolve(page, root=tmp_path)
    with pytest.raises(ResolveError) as rejected:
        overfull = ff.page(size="letter", margins=1).row(
            [_plot("left"), _plot("right")], widths=["third-width", "two-thirds-width"],
            height="third-height", gap=0.1,
        )
        ff.resolve(overfull, root=tmp_path)
    assert "needs 475.2pt of width" in str(rejected.value.__cause__)


def test_review_size_change_reflows_geometry_and_preserves_style_and_pins(tmp_path: Path) -> None:
    path = _plot().save_spec(tmp_path)
    write_annotation_position(path.parent / "annotations.json", annotation_id="labels",
                              item_key="a", dx_pt=12, dy_pt=-14)
    pins = (path.parent / "annotations.json").read_bytes()
    session = ReviewSession(path, root=tmp_path)
    before = ff.resolve(load_spec(session.spec_path), root=tmp_path)
    state = session.payload()["state"]
    presets = state["settings"]["size_presets"]
    assert [entry["value"] for entry in presets["width"]][:4] == [6.5, 3.25, 13 / 3, 13 / 6]
    assert [entry["value"] for entry in presets["height"]] == [9, 4.5, 6, 3]
    assert presets["width"][1]["label"] == "Half · 3.25 in"
    result = session.settings(revision=state["revision"],
                              changes={"width_in": 6.5, "height_in": 4.5})
    after = ff.resolve(load_spec(session.spec_path), root=tmp_path)
    assert _style_signature(before) == _style_signature(after)
    assert mark_centroids(before)["a"] != mark_centroids(after)["a"]
    assert (path.parent / "annotations.json").read_bytes() == pins
    before_pin = next(item for item in state["items"] if item["item_key"] == "a")
    after_pin = next(item for item in result["state"]["items"] if item["item_key"] == "a")
    assert after_pin["saved"] and before_pin["offset"] == after_pin["offset"]
    reopened = ReviewSession(path, root=tmp_path)
    assert reopened.payload()["svg"] == result["svg"]
    assert reopened.payload()["state"]["settings"]["values"]["width_in"] == 6.5
    page = PdfReader(io.BytesIO(ff.to_pdf(load_spec(reopened.spec_path), root=tmp_path))).pages[0]
    assert (float(page.mediabox.width), float(page.mediabox.height)) == (468, 324)


@pytest.mark.parametrize("size", [True, 0, 0.1])
def test_invalid_or_unrenderable_size_keeps_spec_and_pins_atomic(tmp_path: Path, size: object) -> None:
    path = _plot().save_spec(tmp_path)
    write_annotation_position(path.parent / "annotations.json", annotation_id="labels",
                              item_key="a", dx_pt=12, dy_pt=-14)
    session = ReviewSession(path, root=tmp_path)
    before = (path.read_bytes(), (path.parent / "annotations.json").read_bytes(), session.payload()["svg"])
    with pytest.raises(RequestError):
        session.settings(revision=session.payload()["state"]["revision"], changes={"width_in": size})
    assert (path.read_bytes(), (path.parent / "annotations.json").read_bytes(), session.payload()["svg"]) == before


@pytest.mark.parametrize("journal,mm,letters,sizes", [
    ("nature", 183, "lower", {6.0, 7.0, 8.0}),
    ("science", 184, "upper", {8.0, 9.0}),
])
def test_a_journal_theme_sets_widths_letters_and_text_sizes(
    journal: str, mm: float, letters: str, sizes: set[float],
) -> None:
    def plot(name: str) -> ff.Figure:
        return ff.Figure({"Dose": [1, 2, 3], "Response": [2, 4, 3], "Arm": ["A", "B", "A"]}, id=name).add(
            ff.point(), x="Dose", y="Response", color="Arm")

    page = ff.page(size=(f"{journal}-two-column", 70), margins=2, unit="mm", labels="1").row(
        [plot("one"), plot("two")], widths=[86, 86], height=55, gap=5, unit="mm").theme(journal)
    assert page.spec().size.width_pt() == pytest.approx(mm * 72 / 25.4)
    assert page.spec().panel_letters.sequence == letters
    assert {run.size for run in _items(page.resolve().root, geom.GlyphRun)} == sizes
