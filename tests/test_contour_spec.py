"""Contour construction, wire precision and label collisions."""

from __future__ import annotations

import pytest

import finalfigure as ff
from finalfigure.spec.nodes import (
    ContourTransform,
    from_json,
    to_json,
)
from finalfigure.spec.transforms import default_key_column
from finalfigure.spec.validate import SpecValueError

EXACT = 0.12345678901234566


def _data() -> ff.InlineData:
    return ff.InlineData(
        columns={
            "x": (0.0, 1.0, 0.0, 1.0),
            "y": (0.0, 0.0, 1.0, 1.0),
            "z": (0.0, 1.0, 1.0, 2.0),
        },
        dtypes={"x": "f64", "y": "f64", "z": "f64"},
    )


def _builder(levels: tuple[float, ...] = (0.5, 1.0)) -> ff.Figure:
    return ff.Figure(_data(), id="contour-spec").add(
        ff.line(),
        ff.contour(x="x", y="y", z="z", levels=levels),
        x="x",
        y="y",
        color="level",
        detail="path",
        order="order",
        key="contour_key",
    )


@pytest.mark.parametrize(
    "kwargs,match",
    [
        ({"x": "", "y": "y", "z": "z", "levels": [0.5]}, "non-empty"),
        ({"x": "x", "y": "x", "z": "z", "levels": [0.5]}, "distinct"),
        ({"x": "level", "y": "y", "z": "z", "levels": [0.5]}, "reserved"),
        ({"x": "x", "y": "y", "z": "z", "levels": []}, "at least 1"),
        ({"x": "x", "y": "y", "z": "z", "levels": [1.0, 1.0]}, "increasing"),
        ({"x": "x", "y": "y", "z": "z", "levels": [float("nan")]}, "finite"),
    ],
)
def test_contour_construction_validation(kwargs: dict, match: str) -> None:
    with pytest.raises(SpecValueError, match=match):
        ContourTransform(**kwargs)


@pytest.mark.parametrize(
    "levels,label",
    [
        ([0.1234567, 0.1234568], "0.123457"),
        ([1000000.4, 1000000.5], r"1e\+06"),
    ],
)
def test_contour_rejects_colliding_display_labels(
    levels: list[float], label: str
) -> None:
    with pytest.raises(SpecValueError, match=label):
        ff.contour(x="x", y="y", z="z", levels=levels)


def test_contour_wire_round_trip_is_exact_and_normalizes_zero() -> None:
    payload = to_json(_builder((-0.0, EXACT)).spec())
    transform, = payload["layers"][0]["transforms"]
    assert transform == {
        "kind": "contour", "x": "x", "y": "y", "z": "z", "levels": [0.0, EXACT]
    }
    assert transform["levels"][0].hex() == "0x0.0p+0"
    direct = ContourTransform(x="x", y="y", z="z", levels=[-0.0, EXACT])
    assert default_key_column(direct) == "contour_key"
    assert direct.levels[0].hex() == "0x0.0p+0"
    assert to_json(from_json(payload)) == payload


def test_wire_contract_rechecks_contour_invariants_at_stable_path() -> None:
    payload = to_json(_builder().spec())
    transform = payload["layers"][0]["transforms"][0]
    transform["levels"] = [1.0, 1.0]
    with pytest.raises(
        SpecValueError,
        match=r"layers\[0\]\.transforms\[0\]\.levels",
    ):
        from_json(payload)
