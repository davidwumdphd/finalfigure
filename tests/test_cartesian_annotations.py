"""Editable direct labels on declared Cartesian layers use rendered point anchors."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from _server_cases import reset_label, save_label
from _registry import render_doc_svg

import finalfigure as ff
from finalfigure.annotation_overrides import (
    load_all_annotation_positions,
)
from finalfigure.geom import _glyph_runs
from finalfigure.resolve import ResolveError, resolve
from finalfigure.figureserver import RequestError
from finalfigure.reviewserver import ReviewSession
from finalfigure.spec import nodes
from finalfigure.spec.channels import Field


def _data() -> ff.InlineData:
    return ff.InlineData(
        columns={
            "id": ("model-a", "model-b", "model-c", "model-d", "hidden"),
            "other_id": ("other-a", "other-b", "other-c", "other-d", "other-hidden"),
            "display": ("Display A", "Display B", "", " \t ", "Hidden label"),
            "x": (0.2, 0.7, 0.4, 0.5, 0.9),
            "y": (0.35, 0.6, 0.45, 0.4, 0.85),
            "other_x": (0.8, 0.3, 0.6, 0.55, 0.1),
            "other_y": (0.7, 0.2, 0.55, 0.65, 0.15),
            "group": ("A", "B", "A", "A", ""),
        },
        dtypes={
            "id": "str", "other_id": "str", "display": "str",
            "x": "f64", "y": "f64", "other_x": "f64", "other_y": "f64",
            "group": "str",
        },
    )


def _figure(
    order: tuple[str, ...] = ("point", "line"),
    *,
    annotate: bool = True,
    source: ff.InlineData | ff.RefData | None = None,
    from_layer: int | None = None,
) -> nodes.Figure:
    plot = ff.Figure(source if source is not None else _data(), id="layer-labels").theme("default")
    plot = plot.size(400.0, 280.0, unit="pt")
    for kind in order:
        if kind == "point":
            plot = plot.add(ff.point(r=3.0), key="id", x="x", y="y", color="group")
        elif kind == "other_point":
            plot = plot.add(
                ff.point(r=4.0, hollow=True), key="id",
                x="other_x", y="other_y", color="group",
            )
        elif kind == "line":
            plot = plot.add(ff.line(), key="id", x="x", y="y")
        elif kind == "text":
            plot = plot.add(
                ff.text(content="Guide note"), x=ff.val(0.5), y=ff.val(0.9),
            )
        else:
            raise AssertionError(f"unknown test layer {kind}")
    plot = (
        plot.scale(
            x=ff.linear(
                domain=[0.0, 1.0], ticks=[0.0, 0.5, 1.0], tick_labels=["0", "0.5", "1"],
            ),
            y=ff.linear(
                domain=[0.0, 1.0], ticks=[0.0, 0.5, 1.0], tick_labels=["0", "0.5", "1"],
            ),
            color=ff.categorical("group", levels=["A", "B"], blank="skip"),
        )
        .frame(left=40.0, right=40.0, top=24.0, bottom=36.0)
        .guide(axis="x", title="x")
        .guide(axis="y", title="y")
    )
    if annotate:
        plot = plot.annotate(ff.direct_labels(
            id="model-labels", text="display",
            from_layer=order.index("point") if from_layer is None else from_layer,
        )).annotation_overrides("edits/annotations.json")
    return plot.spec()


def _assert_rejected(spec: nodes.Figure, root: Path, message: str) -> None:
    with pytest.raises(ResolveError) as error:
        resolve(spec, root=root)
    assert re.search(message, str(error.value.__cause__))


def test_layered_annotation_sidecar_cannot_escape_root(tmp_path: Path) -> None:
    spec = _figure().clone(annotation_overrides="../outside.json")
    _assert_rejected(spec, tmp_path, "must stay within resource root")


def test_layered_labels_are_invariant_to_row_order(tmp_path: Path) -> None:
    data = _data()
    reversed_data = ff.InlineData(
        columns={name: tuple(reversed(values)) for name, values in data.columns.items()},
        dtypes=data.dtypes,
    )
    a = resolve(_figure(source=data), root=tmp_path)
    b = resolve(_figure(source=reversed_data), root=tmp_path)

    assert a.to_json() == b.to_json()
    assert render_doc_svg(a, include_review_metadata=True) == render_doc_svg(
        b, include_review_metadata=True,
    )


@pytest.mark.parametrize("index", [-1.0, 0.5, 2.0])
def test_invalid_target_index_fails_explicitly(tmp_path: Path, index: float) -> None:
    spec = _figure()
    annotation = spec.annotations[0].clone(from_layer=index)
    _assert_rejected(spec.clone(annotations=[annotation]), tmp_path, "from_layer")


def test_non_point_target_fails_explicitly(tmp_path: Path) -> None:
    _assert_rejected(_figure(from_layer=1), tmp_path, "Point|point")


def test_selected_point_requires_explicit_stable_key(tmp_path: Path) -> None:
    spec = _figure()
    layers = [spec.layers[0].clone(key=None), spec.layers[1]]
    _assert_rejected(spec.clone(layers=layers), tmp_path, "key")


def test_labels_follow_the_keys_of_their_own_layer(tmp_path: Path) -> None:
    spec = _figure(("point", "other_point"), from_layer=1)
    layers = [spec.layers[0], spec.layers[1].clone(key="other_id")]
    drawn = resolve(spec.clone(layers=layers), root=tmp_path)
    assert {run.key for run in _glyph_runs(drawn.root) if run.key} == {"other-a", "other-b"}


def test_transformed_point_target_is_explicitly_unsupported(tmp_path: Path) -> None:
    spec = _figure()
    transformed = spec.layers[0].clone(
        transforms=[ff.aggregate(by="id", fields=["x", "y"], ops=["mean", "mean"])],
        channels={"x": Field("mean_x"), "y": Field("mean_y")},
    )
    _assert_rejected(spec.clone(layers=[transformed, spec.layers[1]]), tmp_path, "transform")


def _review_item(state: dict, *, child_id: str | None = None) -> dict:
    matches = [
        item for item in state["items"]
        if item["item_key"] == "model-a" and item.get("child_id") == child_id
    ]
    assert len(matches) == 1
    return matches[0]


def _review_session(tmp_path: Path) -> ReviewSession:
    (tmp_path / "edits").mkdir()
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(nodes.to_json(_figure(("line", "point", "text")))))
    return ReviewSession(spec_path)


def test_layered_review_save_restart_and_reset_preserve_automatic_placement(
    tmp_path: Path,
) -> None:
    session = _review_session(tmp_path)
    initial = _review_item(session.payload()["state"])
    automatic_svg = session.payload()["svg"]
    assert initial["editable"] is True
    assert initial["saved"] is False

    payload = save_label(
        session,
        annotation_id="model-labels", item_key="model-a", dx_pt=17.25, dy_pt=-12.5,
    )
    item = _review_item(payload["state"])
    assert item["saved"] is True
    assert item["anchor"] == {"x_pt": 104.0, "y_pt": 167.0}
    assert item["offset"] == {"dx_pt": 17.25, "dy_pt": -12.5}
    assert payload["svg"] != automatic_svg
    restarted = ReviewSession(session.spec_path)
    assert _review_item(restarted.payload()["state"]) == item
    assert restarted.payload()["svg"] == payload["svg"]

    reset = reset_label(restarted, annotation_id="model-labels", item_key="model-a")
    assert _review_item(reset["state"]) == initial
    assert reset["svg"] == automatic_svg
    assert load_all_annotation_positions(tmp_path / "edits" / "annotations.json") == {}


def test_layered_review_rejects_off_page_pin_without_publishing_it(
    tmp_path: Path,
) -> None:
    session = _review_session(tmp_path)
    accepted = save_label(
        session,
        annotation_id="model-labels", item_key="model-a", dx_pt=8.0, dy_pt=-4.0,
    )
    sidecar = tmp_path / "edits" / "annotations.json"
    before = sidecar.read_bytes()

    with pytest.raises(RequestError, match="not saved.*outside the physical page"):
        save_label(
            session,
            annotation_id="model-labels", item_key="model-a", dx_pt=500.0, dy_pt=0.0,
        )

    assert sidecar.read_bytes() == before
    assert session.payload()["svg"] == accepted["svg"]
    assert _review_item(ReviewSession(session.spec_path).payload()["state"]) == _review_item(
        accepted["state"],
    )


_SCATTER = {"dose": [1.0, 2.0, 3.0], "response": [2.0, 4.0, 3.0], "name": ["A", "B", "C"],
            "arm": ["x", "y", "x"]}


def _texts(plot: ff.FigureBuilder) -> list[str]:
    return re.findall(r'data-text="([^"]*)"', plot.to_svg())


@pytest.mark.parametrize("change", [
    lambda p: p,
    lambda p: p.scale(x=ff.linear(domain=[0, 100]), y=ff.linear(domain=[0, 100])),
    lambda p: p.guide(legend="none"),
    lambda p: p.guide(legend="color", title="Group").guide(axis="x", title="Dose (mg)"),
    lambda p: p.scale(x=ff.linear().nice(5), y=ff.linear().nice(5)).guide(legend="none"),
])
def test_adding_labels_changes_nothing_else(change) -> None:
    plot = change(ff.Figure(_SCATTER, id="t").add(
        ff.point(opacity=0.5, stroke_color="#ff0000", stroke_width=1.0),
        x="dose", y="response", color="arm", key="name"))
    before = plot.resolve()
    after = plot.annotate(ff.direct_labels(text="name")).resolve()
    kept = [item for item in after.root.items if item[1].id != "labels"]
    assert kept == list(before.root.items)
    assert after.symbols == before.symbols


def test_labels_without_a_key_draw_but_cannot_be_saved(tmp_path: Path) -> None:
    plot = (ff.Figure(_SCATTER, id="t").add(ff.point(), x="dose", y="response")
            .annotate(ff.direct_labels(id="names", text="name")))
    assert [text for text in _texts(plot) if text in "ABC"] == ["A", "B", "C"]
    with pytest.raises(ResolveError) as error:
        plot.annotation_overrides("labels.json").to_svg(root=tmp_path)
    assert "saved label positions need a key" in str(error.value.__cause__)


def test_a_plain_labeled_scatter_can_hide_its_legend() -> None:
    plot = (ff.Figure(_SCATTER, id="t").add(ff.point(), x="dose", y="response", color="arm")
            .scale(x=ff.linear().nice(5), y=ff.linear().nice(5))
            .annotate(ff.direct_labels(text="name")))
    assert "x" in _texts(plot) and "x" not in _texts(plot.guide(legend="none"))
