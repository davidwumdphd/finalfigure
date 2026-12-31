"""Constant text opts into persistent translation through explicit identity."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from _server_cases import reset_label, save_label
import finalfigure as ff
from finalfigure import geom
from finalfigure.annotation_overrides import (
    load_all_annotation_positions,
    write_annotation_position,
)
from _compare import mark_centroids
from finalfigure.resolve import ResolveError, resolve
from finalfigure.figureserver import RequestError
from finalfigure.reviewserver import ReviewSession
from finalfigure.spec import nodes
from finalfigure.spec.builder import FigureBuilder
from finalfigure.spec.channels import Field
from finalfigure.spec.validate import SpecValueError


def _figure(
    *, editable: bool = True, align: str = "center", weight: int = 400,
    sidecar: bool = True, direct_labels: bool = False,
) -> nodes.Figure:
    mark = ff.text(
        content="Group A", dx=3.0, dy=-2.0, align=align, weight=weight,
        **({"id": "group-label"} if editable else {}),
    )
    plot = (
        ff.Figure(
            {
                "key": ["sample-a", "sample-b"],
                "display": ["Sample A", "Sample B"],
                "x": [0.2, 0.7], "y": [0.35, 0.6],
            },
            id="text-review",
        )
        .size(400.0, 280.0, unit="pt")
        .add(ff.point(r=3.0), key="key", x="x", y="y")
        .add(mark, x=ff.val(0.5), y=ff.val(0.75))
        .scale(
            x=ff.linear(domain=[0.0, 1.0], ticks=[0.0, 0.5, 1.0], tick_labels=["0", "0.5", "1"]),
            y=ff.linear(domain=[0.0, 1.0], ticks=[0.0, 0.5, 1.0], tick_labels=["0", "0.5", "1"]),
        )
        .frame(left=40.0, right=40.0, top=24.0, bottom=36.0)
    )
    if sidecar:
        plot = plot.annotation_overrides("annotations.json")
    if direct_labels:
        plot = plot.annotate(ff.direct_labels(id="model-labels", text="display"))
    return plot.spec()


def _text(group: geom.Group) -> tuple[geom.Pos, geom.GlyphRun]:
    for pos, item in group.items:
        if isinstance(item, geom.GlyphRun) and item.text == "Group A":
            return pos, item
        if isinstance(item, geom.Group):
            try:
                child_pos, run = _text(item)
            except LookupError:
                continue
            return geom.Pos(pos.x + child_pos.x, pos.y + child_pos.y), run
    raise LookupError("missing group label")


def _session(root: Path, spec: nodes.Figure | None = None) -> ReviewSession:
    path = root / "spec.json"
    path.write_text(json.dumps(nodes.to_json(_figure() if spec is None else spec)))
    return ReviewSession(path, root=root)


def _item(state: dict, *, child_id: str | None = None) -> dict:
    matches = [
        item for item in state["items"]
        if item["annotation_id"] == "group-label"
        and item.get("child_id") == child_id
    ]
    assert len(matches) == 1
    return matches[0]


def _cause(spec: nodes.Figure, root: Path) -> str:
    with pytest.raises(ResolveError) as error:
        resolve(spec, root=root)
    return str(error.value.__cause__)


def test_saved_offsets_translate_exactly_and_preserve_alignment(
    tmp_path: Path,
) -> None:
    spec = _figure(align="right")
    original = resolve(spec, root=tmp_path)
    before_pos, before_run = _text(original.root)
    write_annotation_position(
        tmp_path / "annotations.json", annotation_id="group-label",
        item_key="group-label", dx_pt=17.25, dy_pt=5.5,
    )
    edited = resolve(spec, root=tmp_path)
    after_pos, after_run = _text(edited.root)
    assert (after_pos.x - before_pos.x, after_pos.y - before_pos.y) == (14.25, 7.5)
    assert after_run.glyphs == before_run.glyphs
    assert after_run.font_id == before_run.font_id
    assert (after_run.anchor_x, after_run.anchor_y) == (200.0, 79.0)
    assert (after_run.drag_dx, after_run.drag_dy) == (17.25, 5.5)
    assert mark_centroids(edited) == mark_centroids(original)


def test_custom_bold_face_keeps_shaping_and_weight_after_translation(tmp_path: Path) -> None:
    from _fontfactory import build_test_font

    regular = tmp_path / "regular.ttf"
    bold = tmp_path / "bold.ttf"
    regular.write_bytes(build_test_font(width=500))
    bold.write_bytes(build_test_font(weight=700, width=650, ps_name="TestSans-Bold"))
    builder = FigureBuilder._wrap(_figure(weight=700)).font(regular, bold, root=tmp_path)
    before_pos, before_run = _text(resolve(builder.spec(), root=tmp_path).root)
    session = _session(tmp_path, builder.spec())
    save_label(
        session,
        annotation_id="group-label", item_key="group-label", dx_pt=-6.5, dy_pt=8.0,
    )
    after_pos, after_run = _text(resolve(builder.spec(), root=tmp_path).root)
    assert after_run.weight == before_run.weight == 700
    assert after_run.font_id == before_run.font_id
    assert after_run.glyphs == before_run.glyphs
    assert (after_pos.x - before_pos.x, after_pos.y - before_pos.y) == (-9.5, 10.0)
    assert _item(ReviewSession(session.spec_path).payload()["state"])["saved"] is True


def test_review_save_restart_reset_returns_to_authored_offsets(tmp_path: Path) -> None:
    session = _session(tmp_path)
    initial = _item(session.payload()["state"])
    original_svg = session.payload()["svg"]
    assert initial["offset"] == {"dx_pt": 3.0, "dy_pt": -2.0}
    assert initial["editable"] is True
    assert initial["saved"] is False
    saved = save_label(
        session,
        annotation_id="group-label", item_key="group-label", dx_pt=17.25, dy_pt=-12.5,
    )
    item = _item(saved["state"])
    assert item["offset"] == {"dx_pt": 17.25, "dy_pt": -12.5}
    assert item["anchor"] == {"x_pt": 200.0, "y_pt": 79.0}
    assert item["saved"] is True
    restarted = ReviewSession(session.spec_path)
    assert _item(restarted.payload()["state"]) == item
    assert restarted.payload()["svg"] == saved["svg"]
    reset = reset_label(restarted, annotation_id="group-label", item_key="group-label")
    assert _item(reset["state"]) == initial
    assert reset["svg"] == original_svg
    assert load_all_annotation_positions(tmp_path / "annotations.json") == {}


def test_rejected_move_does_not_publish_candidate_or_change_other_labels(tmp_path: Path) -> None:
    session = _session(tmp_path, _figure(direct_labels=True))
    save_label(session, annotation_id="model-labels", item_key="sample-a", dx_pt=9.0, dy_pt=-6.0)
    initial_model = next(item for item in session.payload()["state"]["items"] if item["item_key"] == "sample-a")
    saved = save_label(
        session,
        annotation_id="group-label", item_key="group-label", dx_pt=7.0, dy_pt=-5.0,
    )
    sidecar = tmp_path / "annotations.json"
    before = sidecar.read_bytes()
    with pytest.raises(RequestError, match="not saved.*outside the physical page"):
        save_label(
            session,
            annotation_id="group-label", item_key="group-label", dx_pt=600.0, dy_pt=0.0,
        )
    assert sidecar.read_bytes() == before
    assert session.payload()["svg"] == saved["svg"]
    assert next(item for item in session.payload()["state"]["items"] if item["item_key"] == "sample-a") == initial_model
    reset_label(session, annotation_id="group-label", item_key="group-label")
    assert load_all_annotation_positions(sidecar)["model-labels"]["sample-a"].dx_pt == 9.0


def test_text_sidecar_respects_explicit_resource_root_and_rejects_escape(tmp_path: Path) -> None:
    root = tmp_path / "resource"
    root.mkdir()
    write_annotation_position(
        root / "annotations.json", annotation_id="group-label", item_key="group-label",
        dx_pt=10.0, dy_pt=11.0,
    )
    _, run = _text(resolve(_figure(), root=root).root)
    assert (run.drag_dx, run.drag_dy) == (10.0, 11.0)
    assert "must stay within resource root" in _cause(
        _figure().clone(annotation_overrides="../annotations.json"), root,
    )


def test_text_ids_validate_in_saved_specs_and_in_memory() -> None:
    identifier = "group/label"
    spec = _figure()
    payload = nodes.to_json(spec)
    payload["layers"][1]["mark"]["id"] = identifier
    with pytest.raises(SpecValueError, match="id"):
        nodes.from_json(payload)
    with pytest.raises(SpecValueError, match="id"):
        ff.text(id=identifier)


@pytest.mark.parametrize("collision", ["text", "direct"])
def test_text_identity_cannot_collide_with_any_annotation(
    tmp_path: Path, collision: str,
) -> None:
    spec = _figure()
    if collision == "text":
        spec = spec.clone(layers=[*spec.layers, spec.layers[1]])
    else:
        spec = spec.clone(annotations=[ff.direct_labels(id="group-label", text="display")])
    with pytest.raises(SpecValueError, match="duplicate.*id"):
        nodes.from_json(nodes.to_json(spec))
    assert "duplicate" in _cause(spec, tmp_path)


@pytest.mark.parametrize("change", [{"content": " \t "}, {"angle": 12.0}])
def test_empty_or_rotated_text_cannot_opt_into_translation(tmp_path: Path, change: dict) -> None:
    spec = _figure()
    text = spec.layers[1].clone(mark=spec.layers[1].mark.clone(**change))
    reason = _cause(spec.clone(layers=[spec.layers[0], text]), tmp_path)
    assert "text" in reason.lower()
    assert any(word in reason.lower() for word in ("empty", "content", "rotat", "angle"))


def test_editable_text_rejects_transforms_and_nonconstant_anchors(tmp_path: Path) -> None:
    spec = _figure()
    point = spec.layers[0].clone(
        transforms=[ff.aggregate(by="key", fields=["x", "y"], ops=["mean", "mean"])],
        channels={"x": Field("mean_x"), "y": Field("mean_y")},
    )
    assert "transform" in _cause(spec.clone(layers=[point, spec.layers[1]]), tmp_path)
    text = spec.layers[1].clone(channels={"x": Field("x"), "y": Field("y")})
    assert "constant" in _cause(spec.clone(layers=[spec.layers[0], text]), tmp_path).lower()


def test_text_identity_and_pins_survive_row_and_layer_reordering(tmp_path: Path) -> None:
    spec = _figure()
    write_annotation_position(
        tmp_path / "annotations.json", annotation_id="group-label", item_key="group-label",
        dx_pt=9.5, dy_pt=-8.5,
    )
    data = spec.data
    reversed_data = ff.InlineData(
        columns={name: tuple(reversed(values)) for name, values in data.columns.items()},
        dtypes=data.dtypes,
    )
    reordered = spec.clone(data=reversed_data, layers=list(reversed(spec.layers)))
    first = resolve(spec, root=tmp_path)
    second = resolve(reordered, root=tmp_path)
    assert _text(first.root) == _text(second.root)
    assert mark_centroids(first) == mark_centroids(second)


def test_page_routes_text_edits_to_only_the_named_child(tmp_path: Path) -> None:
    children = [
        _figure().clone(id=child, annotation_overrides=f"{child}.json")
        for child in ("left", "right")
    ]
    page = ff.page(size=(1000.0, 400.0), margins=40.0, unit="pt").row(
        children, widths=[400.0, 400.0], height=280.0, gap=40.0, unit="pt",
    )
    session = ReviewSession(page.save_spec(tmp_path), root=tmp_path)
    before = session.payload()["state"]
    for child in ("left", "right"):
        assert _item(before, child_id=child)["anchor"] == {"x_pt": 200.0, "y_pt": 79.0}
    with pytest.raises(RequestError, match="unknown page child None"):
        save_label(session, annotation_id="group-label", item_key="group-label", dx_pt=5.0, dy_pt=6.0)
    saved = save_label(
        session,
        child_id="right", annotation_id="group-label", item_key="group-label", dx_pt=5.0, dy_pt=6.0,
    )
    assert _item(saved["state"], child_id="left") == _item(before, child_id="left")
    assert _item(saved["state"], child_id="right")["offset"] == {"dx_pt": 5.0, "dy_pt": 6.0}
    assert not (session.home / "left.json").exists()
    assert load_all_annotation_positions(session.home / "right.json")["group-label"]["group-label"].dx_pt == 5.0
    assert _item(ReviewSession(session.spec_path, root=tmp_path).payload()["state"], child_id="right") == _item(saved["state"], child_id="right")
