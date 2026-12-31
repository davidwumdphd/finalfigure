"""Export-only editable review metadata for DirectLabel items.

A review render carries, per movable label, the identity and geometry a browser
needs to begin a drag in the right place: the annotation id, the literal item
key, the anchor the placement solver ran against, and the resolved absolute
offset. Normal exports and canonical IR3 must not see any of it.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from xml.etree import ElementTree

import pytest

import finalfigure as ff
from finalfigure import geom
from _authors import RESOLVE_ROOT, build_pr_scatter_figure
from _registry import build_doc, render_doc_svg
from _themes import theme_reference
from finalfigure.resolve.scatter import _direct_label
from finalfigure.spec import nodes


SVG_NS = "{http://www.w3.org/2000/svg}"

# The labeled scatter labels one point per synthetic row.
F0_LABEL_COUNT = 12


def _shared_figure(tmp_path: Path, *, annotation_id: str | None) -> nodes.Figure:
    """The labeled-scatter spec rewired onto one Figure-level shared adjustment sidecar."""
    legacy = build_pr_scatter_figure().spec()
    direct_label = _direct_label(legacy)
    assert direct_label is not None
    (tmp_path / "fixtures").mkdir(exist_ok=True)
    shutil.copyfile(
        RESOLVE_ROOT / "fixtures" / "pr_scatter.csv",
        tmp_path / "fixtures" / "pr_scatter.csv",
    )
    return legacy.clone(
        annotation_overrides="annotations.json",
        annotations=[direct_label.clone(id=annotation_id, overrides=None)],
    )


def test_public_export_entry_points_cannot_reach_review_metadata(
    tmp_path: Path,
) -> None:
    spec = _shared_figure(tmp_path, annotation_id="model-labels")

    assert "data-ff-" not in ff.to_svg(spec, root=tmp_path, theme=theme_reference())
    assert "data-ff-" not in ff.to_html(spec, root=tmp_path, theme=theme_reference())
    assert b"data-ff-" not in ff.to_pdf(spec, root=tmp_path, theme=theme_reference())
    assert b"data-ff-" not in ff.to_png(spec, root=tmp_path, theme=theme_reference())

    target = tmp_path / "figure.svg"
    ff.savefig(spec, target, root=tmp_path, theme=theme_reference())
    assert "data-ff-" not in target.read_text(encoding="utf-8")


def test_named_labels_can_be_dragged_and_unnamed_ones_cannot(tmp_path: Path) -> None:
    for annotation_id, count in (("model-labels", F0_LABEL_COUNT), (None, 0)):
        spec = _shared_figure(tmp_path, annotation_id=annotation_id)
        svg = render_doc_svg(ff.resolve(spec, root=tmp_path, theme=theme_reference()), include_review_metadata=True)
        assert svg.count(' data-ff-editable="translate"') == count


def test_review_anchor_is_the_marker_centre_the_solver_used() -> None:
    doc = build_doc("precision-recall")
    svg = render_doc_svg(doc, include_review_metadata=True)
    assert svg.count(" data-ff-item-key=") == F0_LABEL_COUNT
    assert " data-ff-annotation-id=" not in svg
    assert " data-ff-editable=" not in svg
    placed = [(item, at) for item, at, *_ in geom._placed_items(doc.root)]
    markers = [geom._apply(at, *point) for item, at in placed if isinstance(item, geom.Markers)
               for point in item.positions]
    runs = [(item, at) for item, at in placed if isinstance(item, geom.GlyphRun) and item.key is not None]
    assert len(runs) == F0_LABEL_COUNT

    for run, at in runs:
        assert run.anchor_x is not None
        assert run.anchor_y is not None
        assert run.drag_dx is not None
        assert run.drag_dy is not None
        # The run origin is the placed box's top-left plus the 1pt box padding.
        assert geom._apply(at, 0, 0)[0] == run.anchor_x + run.drag_dx + 1.0
        assert (run.anchor_x, run.anchor_y) == pytest.approx(
            min(
                markers,
                key=lambda p: abs(p[0] - run.anchor_x) + abs(p[1] - run.anchor_y),
            ),
            abs=1e-9,
        )


def _one_run_doc(run: geom.GlyphRun) -> geom.Document:
    return geom.Document(
        width_pt=10.0,
        height_pt=10.0,
        root=geom.Group(role="root", id="root", items=((geom.Pos(0.0, 0.0), run),)),
    )


def test_review_attributes_round_trip_hostile_item_keys() -> None:
    item_key = 'a"b<c>&dé/e'
    doc = _one_run_doc(
        geom.GlyphRun(
            font_id="label",
            size=8.0,
            glyphs=(),
            text="label",
            byte_ranges=(),
            key=item_key,
            drag_dx=1.2345,
            drag_dy=-0.0004,
            annotation_id="model-labels",
            child_id='child"<&/id',
            anchor_x=1234.5678,
            anchor_y=-1020.5004,
            translatable=True,
        )
    )

    element = ElementTree.fromstring(
        render_doc_svg(doc, include_review_metadata=True)
    ).find(f".//{SVG_NS}text")
    assert element is not None

    assert element.get("data-ff-item-key") == item_key
    assert element.get("data-ff-annotation-id") == "model-labels"
    assert element.get("data-ff-child-id") == 'child"<&/id'
    assert element.get("data-ff-editable") == "translate"
    assert element.get("data-ff-anchor-x") == "1234.568"
    assert element.get("data-ff-anchor-y") == "-1020.5"
    # The sidecar canon: 0.001pt, signed zero normalized.
    assert element.get("data-ff-dx") == "1.234"
    assert element.get("data-ff-dy") == "0"


def test_a_label_moves_together_with_its_accent() -> None:
    note = ff.text(content="X\u0304", id="mean")
    plot = ff.Figure({"x": [1.0, 2.0], "y": [1.0, 2.0]}).add(ff.point(), x="x", y="y").add(
        note, x=ff.val(1.5), y=ff.val(1.8)).scale(
            x=ff.linear(domain=[0, 3], ticks=[0, 3]), y=ff.linear(domain=[0, 3], ticks=[0, 3])).frame(
                40, 20, 20, 40).annotation_overrides("annotations.json")
    svg = ElementTree.fromstring(render_doc_svg(plot.resolve(), include_review_metadata=True))
    (moved,) = svg.findall('.//*[@data-ff-editable="translate"]')
    assert "".join(moved.itertext()) == "X\u0304"
