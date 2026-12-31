"""Typed and strict-wire coverage for top-level page specs."""

from __future__ import annotations

import json
import math

import pytest

import finalfigure as ff
from finalfigure.spec import nodes
from finalfigure.spec.properties import UNSET
from finalfigure.spec.validate import SpecValueError


_ROOT_KEYS = "kind version id size margins_pt row_gap_pt theme_ref fonts panel_letters rows".split()
_LETTER_KEYS = "sequence prefix suffix size_pt weight color gap_pt placement".split()


_DECLARED_FACES = [
    {
        "family": "House Sans",
        "weight": 400,
        "path": "house-regular.ttf",
        "sha256": "a" * 64,
    },
    {
        "family": "House Sans",
        "weight": 900,
        "path": "house-black.ttf",
        "sha256": "b" * 64,
    },
]


def _child(child_id: str, *, w: float = 234.0, h: float = 216.0) -> nodes.Figure:
    return (
        ff.Figure({"x": [1.0], "y": [2.0]}, id=child_id).theme("default")
        .size(w, h, "pt")
        .add(ff.point(), x="x", y="y")
        .spec()
    )


def _page(**overrides: object) -> nodes.Page:
    fields: dict = {
        "id": "two-panel-results",
        "size": nodes.PhysicalSize(612.0, 792.0, "pt"),
        "margins_pt": [54.0, 54.0, 54.0, 54.0],
        "row_gap_pt": 24.0,
        "theme_ref": "default",
        "fonts": [],
        "panel_letters": nodes.PanelLetters(),
        "rows": [
            nodes.PageRow(
                gap_pt=36.0,
                cells=[
                    nodes.PageCell(figure=_child("left")),
                    nodes.PageCell(figure=_child("right")),
                ],
            )
        ],
    }
    fields.update(overrides)
    return nodes.Page(**fields)


def _payload(**overrides: object) -> dict:
    return nodes.page_to_json(_page(**overrides))


# codec


def test_page_wire_is_closed_exact_and_round_trips() -> None:
    payload = _payload()
    assert list(payload) == _ROOT_KEYS
    assert payload["version"] == nodes.VERSION
    assert payload["kind"] == "page"
    assert payload["size"] == {"w": 612.0, "h": 792.0, "unit": "pt"}
    assert payload["margins_pt"] == [54.0, 54.0, 54.0, 54.0]
    assert payload["row_gap_pt"] == 24.0
    assert payload["fonts"] == []
    assert list(payload["panel_letters"]) == _LETTER_KEYS
    assert list(payload["rows"][0]) == ["gap_pt", "cells"]
    assert list(payload["rows"][0]["cells"][0]) == ["figure"]
    assert [
        cell["figure"]["id"] for cell in payload["rows"][0]["cells"]
    ] == ["left", "right"]
    nodes.page_from_json(payload)
    assert nodes.page_to_json(nodes.page_from_json(payload)) == payload


def test_page_codec_preserves_authored_binary64() -> None:
    margin = 53.999999999999993
    size_pt = 10.000000000000002
    payload = _payload(
        margins_pt=[margin, margin, margin, margin],
        panel_letters=nodes.PanelLetters(size_pt=size_pt),
    )
    reloaded = json.loads(json.dumps(payload, sort_keys=True, allow_nan=False))
    assert nodes.page_to_json(nodes.page_from_json(reloaded)) == payload
    assert payload["margins_pt"][0] == margin
    assert payload["panel_letters"]["size_pt"] == size_pt


@pytest.mark.parametrize("path,value,reason", [
    ("rows[0].cells", [], "at least 1"),
    ("margins_pt", [54] * 3, "exactly 4"),
    ("margins_pt", [54, 54, -1, 54], "must be >= 0"),
    ("panel_letters.prefix", "\x01", "control characters"),
    ("rows[0].cells[0].panel_label", "A\x01", "control characters"),
    ("rows[0].cells[0].figure", UNSET, "missing required"),
    ("rows[0].cells[1].figure.id", "left", "duplicate child id"),
    ("rows[0].cells[0].figure.page_overflow", "clip", "must not clip"),
    ("rows[0].cells[0].figure.size.w", 0, "must be > 0"),
    ("rows[0].cells[0].figure.size.w", math.inf, "finite number"),
    ("rows[0].cells[1].figure.fonts", [_DECLARED_FACES[0]], "must equal $.fonts"),
    ("rows[0].cells[1].figure.data.dtypes.x", UNSET, "same columns"),
])
def test_invalid_page_field(path: str, value: object, reason: str) -> None:
    payload = _payload()
    target = payload
    *parents, key = path.split(".")
    for part in parents:
        field, _, index = part.partition("[")
        target = target[field]
        if index:
            target = target[int(index[:-1])]
    if value is UNSET:
        del target[key]
    else:
        target[key] = value

    with pytest.raises(SpecValueError) as error:
        nodes.page_from_json(payload)
    location = ".".join(parents) if value is UNSET or key == "extra" else path
    prefix = f"spec.json $.{location}" if location else "spec.json $"
    assert str(error.value).startswith((prefix + ":", prefix + "["))
    assert reason in str(error.value)


def test_page_version_mismatch_reports_the_migration_hint() -> None:
    with pytest.raises(SpecValueError, match="version 1 != expected 2"):
        nodes.page_from_json(dict(_payload(), version=1))


# ``_resolve_under_root`` resolves the declared path, so these spellings are one
# sidecar and would silently share one pin.
@pytest.mark.parametrize("second", [
    "elsewhere/../overrides/labels.json",
    "Overrides/Labels.json",
])
def test_equivalent_annotation_overrides_spellings_collide(second: str) -> None:
    payload = _payload()
    cells = payload["rows"][0]["cells"]
    cells[0]["figure"]["annotation_overrides"] = "overrides/labels.json"
    cells[1]["figure"]["annotation_overrides"] = second
    with pytest.raises(SpecValueError) as exc_info:
        nodes.page_from_json(payload)
    assert str(exc_info.value) == (
        "spec.json $.rows[0].cells[1].figure.annotation_overrides: 'left' and 'right' would both keep "
        f"their moved labels in {second!r}; give each figure its own file with .annotation_overrides(...)."
    )


def test_only_label_suppression_is_legal_without_panel_letters() -> None:
    payload = _payload(panel_letters=None)
    cell = payload["rows"][0]["cells"][0]
    cell["panel_label"] = None
    assert nodes.page_from_json(payload).rows[0].cells[0].panel_label is None
    cell["panel_label"] = "A"
    with pytest.raises(SpecValueError, match="panel_letters is null"):
        nodes.page_from_json(payload)


def test_a_title_follows_its_panel_letter_and_is_saved() -> None:
    page = ff.page(size=(6, 3), labels="a").row(
        [_child("left"), _child("right")], widths=[3, 3], height=2, titles=["Survival", ""])
    saved = nodes.page_from_json(json.loads(json.dumps(page.to_json())))
    assert saved.to_wire() == page.to_json()
    letters = [group for _, group in ff.resolve(saved).root.items if group.id.startswith("panel-label/")]
    assert [group.items[0][1].text for group in letters] == ["a  Survival", "b"]
    with pytest.raises(SpecValueError, match="panel_letters is null"):
        ff.page(size=(6, 3)).row([_child("left")], widths=[3], height=2, titles=["Survival"])


def test_page_font_weights_require_a_regular_and_the_selected_face() -> None:
    payload = _payload()
    payload["fonts"] = list(_DECLARED_FACES)
    for cell in payload["rows"][0]["cells"]:
        cell["figure"]["fonts"] = list(_DECLARED_FACES)
    with pytest.raises(SpecValueError, match="expected one of 400, 900"):
        nodes.page_from_json(payload)
    payload["panel_letters"]["weight"] = 900
    nodes.page_from_json(payload)
    payload["fonts"].pop(0)
    for cell in payload["rows"][0]["cells"]:
        cell["figure"]["fonts"].pop(0)
    with pytest.raises(SpecValueError, match="regular weight 400"):
        nodes.page_from_json(payload)


@pytest.mark.parametrize("kind", ("page", "composite"))
def test_nested_documents_are_rejected_by_kind(kind: str) -> None:
    nested = (
        _payload()
        if kind == "page"
        else nodes.compose_to_json(nodes.Compose(rows=[[_child("inner")]]))
    )
    payload = _payload()
    payload["rows"][0]["cells"][0]["figure"] = nested
    with pytest.raises(SpecValueError) as exc_info:
        nodes.page_from_json(payload)
    assert str(exc_info.value) == (
        f"spec.json $.rows[0].cells[0].figure: expected a figure, got a nested "
        f"{kind!r} document."
    )


def test_alphabet_exhaustion_only_applies_to_automatic_letters() -> None:
    rows = [
        nodes.PageRow(gap_pt=0, cells=[nodes.PageCell(figure=_child(str(i)))])
        for i in range(28)
    ]
    decimal = nodes.PanelLetters(sequence="decimal")
    payload = _payload(rows=rows, panel_letters=decimal)
    nodes.page_from_json(payload)
    payload["panel_letters"]["sequence"] = "upper"
    with pytest.raises(SpecValueError, match=r"rows\[26\].*at most 26.*row-major position 26"):
        nodes.page_from_json(payload)
    payload["rows"][26]["cells"][0]["panel_label"] = "AA"
    with pytest.raises(SpecValueError, match=r"rows\[27\].*row-major position 27"):
        nodes.page_from_json(payload)
    payload["rows"][27]["cells"][0]["panel_label"] = None
    nodes.page_from_json(payload)
