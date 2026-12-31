"""Typed and strict-wire coverage for top-level composite specs."""

from __future__ import annotations

import copy

import pytest

import finalfigure as ff
from finalfigure.spec import nodes
from finalfigure.spec.validate import SpecValueError


def _child(child_id: str = "child") -> nodes.Figure:
    return (
        ff.Figure({"x": [1.0], "y": [2.0]}, id=child_id)
        .add(ff.point(), x="x", y="y")
        .spec()
    )


def _payload() -> dict:
    return nodes.compose_to_json(
        nodes.Compose(
            id="grid",
            theme_ref="default",
            gutter_pt=None,
            labels="a",
            label_size_pt=11.25,
            label_weight=600,
            rows=[[_child("left"), _child("right")]],
        )
    )


def test_composite_wire_is_closed_exact_and_round_trips() -> None:
    payload = _payload()
    assert list(payload) == [
        "kind",
        "version",
        "id",
        "theme_ref",
        "gutter_pt",
        "labels",
        "label_size_pt",
        "label_weight",
        "rows",
    ]
    assert payload["version"] == nodes.VERSION
    assert payload["kind"] == "composite"
    assert payload["gutter_pt"] is None
    assert payload["label_size_pt"] == 11.25
    assert [child["id"] for child in payload["rows"][0]] == ["left", "right"]
    nodes.compose_from_json(payload)
    assert nodes.compose_to_json(nodes.compose_from_json(payload)) == payload


@pytest.mark.parametrize(("child_id", "detail"), [
    ("", "must be a single non-empty relative path component"),
    ("a/b", "must be a single non-empty relative path component"),
])
def test_composed_child_ids_are_safe_reference_prefixes(
    child_id: str,
    detail: str,
) -> None:
    payload = _payload()
    payload["rows"][0][0]["id"] = child_id
    with pytest.raises(SpecValueError) as exc_info:
        nodes.compose_from_json(payload)
    assert str(exc_info.value) == (
        f"spec.json $.rows[0][0].id: child id {child_id!r} {detail}."
    )


def test_letter_labels_reject_more_than_twenty_six_children() -> None:
    payload = _payload()
    prototype = payload["rows"][0][0]
    payload["rows"] = []
    for index in range(27):
        child = copy.deepcopy(prototype)
        child["id"] = f"child-{index:02d}"
        payload["rows"].append([child])
    with pytest.raises(SpecValueError) as exc_info:
        nodes.compose_from_json(payload)
    assert str(exc_info.value) == (
        "spec.json $.labels: letter labels support at most 26 children, "
        "got 27; use '1'."
    )
