from __future__ import annotations

import pytest

import finalfigure as ff
from finalfigure.spec import nodes
from finalfigure.spec.validate import SpecValueError


def _valid_payload() -> dict:
    return (
        ff.Figure(
            ff.InlineData(
                columns={
                    "id": ("row-1",),
                    "x": (1.0,),
                    "y": (2.0,),
                },
                dtypes={"id": "str", "x": "f64", "y": "f64"},
            ),
            id="schema-validation",
        )
        .size(320.0, 240.0, unit="pt")
        .frame(20.0, 10.0, 10.0, 20.0)
        .add(ff.point(shape="M 0 -1 L 1 1 L -1 1 Z"), key="id", x="x", y="y")
        .scale(
            x=ff.linear(
                domain=(0.0, 2.0),
                ticks=(0.0, 1.0, 2.0),
                tick_labels=("0", "1", "2"),
            )
        )
        .guide(axis="x", title="X")
        .annotate(ff.direct_labels(text="id"))
        .to_json()
    )


def _reject(payload: dict, message: str) -> None:
    with pytest.raises(SpecValueError) as exc:
        nodes.from_json(payload)
    assert str(exc.value) == f"spec.json {message}."


def test_unknown_properties() -> None:
    payload = _valid_payload()
    payload["layers"][0]["channels"]["x"]["typo"] = True
    _reject(payload, "$.layers[0].channels.x: expected {'field': <column name>} or {'value': <constant>}, got {'field': 'x', 'typo': True}")
    _reject(dict(_valid_payload(), zzz=True, aaa=True), "$: unknown property 'zzz'")


@pytest.mark.parametrize("field,value,reason", [
    ("w", "320", "expected a number, got '320' (str)"),
    ("w", 10**400, "number is outside the finite binary64 range"),
    ("unit", "px", "expected one of 'cm', 'in', 'mm', 'pt'; got 'px'"),
])
def test_invalid_size(field: str, value: object, reason: str) -> None:
    payload = _valid_payload()
    payload["size"][field] = value
    _reject(payload, f"$.size.{field}: {reason}")


def test_an_integer_too_large_to_save_is_rejected() -> None:
    payload = dict(_valid_payload(), layout=nodes.facet_grid("id").to_wire() | {"cols": 10**400})
    _reject(payload, "$.layout.cols: integer is outside the signed 64-bit range")


def test_inline_dtype_declarations() -> None:
    payload = _valid_payload()
    dtypes = payload["data"]["dtypes"]
    dtypes["ghost"] = "f64"
    _reject(payload, "$.data.dtypes: columns and dtypes must name the same columns; 'ghost' is in only one")
    del dtypes["ghost"]
    dtypes["x"] = "float"
    _reject(payload, "$.data.dtypes.x: expected one of 'f64', 'i64', 'str'; got 'float'")
    del dtypes["x"]
    _reject(payload, "$.data.dtypes: columns and dtypes must name the same columns; 'x' is in only one")


def test_unequal_column_lengths() -> None:
    payload = _valid_payload()
    payload["data"]["columns"]["x"].append(3.0)
    _reject(payload, "$.data: InlineData columns must have equal lengths; got id=1, x=2, y=1")


@pytest.mark.parametrize("dtype,value,reason", [
    ("f64", "1.0", "expected a number, got '1.0' (str)"),
    ("i64", 2**63, "integer is outside the signed 64-bit range"),
    ("f64", float("nan"), "expected a finite number, got nan"),
])
def test_invalid_inline_values(dtype: str, value: object, reason: str) -> None:
    payload = _valid_payload()
    payload["data"]["dtypes"]["x"] = dtype
    payload["data"]["columns"]["x"][0] = value
    _reject(payload, f"$.data.columns.x[0]: {reason}")


def test_inline_data_allows_explicit_missing_values() -> None:
    payload = _valid_payload()
    payload["data"]["dtypes"]["y"] = "i64"
    payload["data"]["columns"] = {"id": [None], "x": [None], "y": [None]}
    assert nodes.from_json(payload).data.columns == {
        "id": (None,), "x": (None,), "y": (None,)
    }


def test_scale_tick_labels_must_match_declared_ticks() -> None:
    payload = _valid_payload()
    payload["scales"]["x"]["tick_labels"].pop()
    _reject(payload, "$.scales.x.tick_labels: expected 3 items to match 'ticks'; got 2")


def test_unknown_discriminator_reports_stable_choices() -> None:
    payload = _valid_payload()
    payload["layers"][0]["mark"]["kind"] = "pont"

    with pytest.raises(SpecValueError) as exc_info:
        nodes.from_json(payload)

    message = str(exc_info.value)
    assert message.startswith(
        "spec.json $.layers[0].mark.kind: expected one of "
    )
    assert message.endswith("got 'pont' (did you mean 'point'?).")


def test_channel_cannot_mix_value_and_field_variants() -> None:
    payload = _valid_payload()
    payload["layers"][0]["channels"]["x"]["value"] = 1.0

    _reject(payload, "$.layers[0].channels.x: expected {'field': <column name>} or {'value': <constant>}, got {'field': 'x', 'value': 1.0}")


def test_version_mismatch_keeps_the_existing_migration_message() -> None:
    payload = _valid_payload()
    payload["version"] = 999
    _reject(payload, "version 999 != expected 2. Save it again with this version of finalfigure")


def test_a_file_saved_by_an_earlier_version_still_loads() -> None:
    payload = _valid_payload()
    earlier = dict(payload, cohort=None, params=[{"type": "number", "name": "radius", "value": 3.5}])
    assert nodes.to_json(nodes.from_json(earlier)) == payload

    framed = nodes.from_json({name: v for name, v in payload.items() if name != "layout"} | {"panel_insets": [40, 12, 8, 30]})
    assert nodes.to_json(framed)["layout"] == {
        "kind": "declared_panel", "left": 40.0, "right": 12.0, "top": 8.0, "bottom": 30.0}

    square = dict(payload["layers"][0], mark={"kind": "bar", "baseline": 0.0})
    assert nodes.from_json(dict(payload, layers=[square])).layers[0].mark.corner_radius == 0.0
