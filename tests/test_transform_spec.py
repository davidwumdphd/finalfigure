"""Transform construction, validation, and lossless saved specifications."""


import pytest

import finalfigure as ff
from finalfigure.spec import nodes
from finalfigure.spec.nodes import (
    Bin,
    from_json,
    to_json,
)
from finalfigure.spec.validate import SpecValueError

EXACT = 0.12345678901234566


def _data() -> ff.InlineData:
    return ff.InlineData(
        columns={
            "group": ("a", "a", "b"),
            "value": (1.0, 2.0, 3.0),
        },
        dtypes={"group": "str", "value": "f64"},
    )


def _hist_builder() -> ff.FigureBuilder:
    return ff.Figure(_data()).add(
        ff.rect_xy(), ff.bin("value", width=EXACT, start=0.0),
        x="bin_start", x2="bin_end", y="zero", y2="count",
    )


def test_transform_factories_reject_bad_numbers() -> None:
    with pytest.raises(SpecValueError, match="count"):
        ff.Figure(_data()).hist("value", count=0.9)
    with pytest.raises(SpecValueError, match="window"):
        ff.smooth("rolling", "x", "y", window=3.9)
    with pytest.raises(SpecValueError, match="grid_count"):
        ff.regress("x", "y", output="band", grid_count=3.9)
    with pytest.raises(SpecValueError, match="width"):
        Bin(field="value", width=float("nan"))
    with pytest.raises(SpecValueError, match="start"):
        Bin(field="value", width=0.5, start=float("inf"))


def test_transform_codec_unknown_kind_raises() -> None:
    with pytest.raises(ValueError, match="nope"):
        nodes.TransformSpec.from_wire({"kind": "nope"})


def test_saved_spec_round_trip_preserves_binary64() -> None:
    plot = ff.Figure({"dose": [0., 1., 2.], "value": [1., 2., 3.], "group": ["a", "a", "b"]})
    for builder in (
        _hist_builder(),
        plot.add(ff.point(), ff.aggregate("group", ["value"], ["mean"]), x="group", y="mean_value"),
        plot.add(ff.line(), ff.regress("value", "dose", ci=EXACT), x="x", y="fit"),
        plot.add(ff.line(), ff.smooth("loess", "value", "value", span=EXACT), x="x", y="smooth"),
        plot.add(ff.line(), ff.density("value", bandwidth=EXACT, grid=[0., 4., 9.]), x="x", y="density"),
        plot.add(ff.rect_xy(), ff.box_stats("value", "group", ["a", "b"]),
                 x="x_lo", x2="x_hi", y="q1", y2="q3"),
    ):
        payload = to_json(builder.spec())
        nodes.from_json(payload)
        loaded = from_json(payload)
        assert to_json(loaded) == payload
        original = builder.spec().layers[0].transforms[0]
        assert type(loaded.layers[0].transforms[0]) is type(original)


# schema: closed objects + union + cross-field contract


def _hist_payload() -> dict:
    return to_json(_hist_builder().spec())


@pytest.mark.parametrize("transforms,match", [
    ({"kind": "bin", "field": "value"}, "expected a list"),
    ([{"kind": "bin", "field": "v", "anchor": 1.0}], "unknown property 'anchor'"),
    ([{"kind": "bin", "field": "v", "count": 1.5}], "count"),
    ([{"kind": "nope"}], "'nope'"),
])
def test_transform_wire_structure(transforms: dict | list, match: str) -> None:
    payload = _hist_payload()
    payload["layers"][0]["transforms"] = transforms
    with pytest.raises(SpecValueError, match=match):
        nodes.from_json(payload)


@pytest.mark.parametrize(
    "transform,match",
    [
        ({"kind": "bin", "field": "v", "count": 2, "width": 0.5}, "width"),
        ({"kind": "bin", "field": "v", "width": -1}, "width"),
        ({"kind": "bin", "field": "v", "count": -3}, "count"),
        ({"kind": "bin", "field": "v", "start": 0.0}, "start"),
        ({"kind": "aggregate", "by": "g", "fields": ["a", "b"], "ops": ["mean"]}, "ops"),
        ({"kind": "aggregate", "by": "g", "fields": ["v"], "ops": ["avg"]}, "'avg'"),
        ({"kind": "regress", "x": "dose", "y": "dose"}, "distinct"),
        ({"kind": "regress", "x": "dose", "y": "response", "ci": 1.0}, "ci"),
        ({"kind": "regress", "x": "x", "y": "y", "ci": 0.0}, "ci"),
        ({"kind": "regress", "x": "x", "y": "y", "output": "band", "grid_count": 1}, "grid_count"),
        ({"kind": "regress", "x": "x", "y": "y", "grid_count": 20}, "only used"),
        ({"kind": "smooth", "method": "rolling", "x": "", "y": "v"}, "x"),
        ({"kind": "smooth", "method": "rolling", "x": "x", "y": "y", "window": 0}, "window"),
        ({"kind": "smooth", "method": "loess", "x": "x", "y": "y", "span": 1.1}, "span"),
        ({"kind": "smooth", "method": "loess", "x": "x", "y": "y", "key": "id"}, "key"),
        ({"kind": "smooth", "method": "rolling", "x": "x", "y": "y", "span": 0.5}, "span"),
        ({"kind": "smooth", "method": "loess", "x": "x", "y": "y", "window": 7}, "window"),
        ({"kind": "density", "field": "v", "bandwidth": -1.0}, "bandwidth"),
        ({"kind": "density", "field": "v", "grid": [0.0, 1.0]}, "grid"),
        ({"kind": "density", "field": "v", "grid": [1.0, 0.0, 10.0]}, "grid"),
        ({"kind": "density", "field": "v", "grid": [0.0, 1.0, 2.5]}, "grid"),
        ({"kind": "density", "field": "v", "halfwidth": 0.0}, "halfwidth"),
        ({"kind": "density", "field": "v", "by": "group"}, "by"),
        ({"kind": "density", "field": "v", "output": "violin_edges", "by": "g"}, "requires"),
        ({"kind": "box_stats", "value": "v", "by": "v", "levels": ["a"]}, "distinct"),
        ({"kind": "box_stats", "value": "v", "by": "g", "levels": []}, "at least 1"),
        ({"kind": "box_stats", "value": "v", "by": "g", "levels": ["a", "a"]}, "unique"),
        ({"kind": "box_stats", "value": "v", "by": "g", "levels": ["a"], "whisker": 0.0}, "whisker"),
        ({"kind": "box_stats", "value": "v", "by": "g", "levels": ["a"], "key": "id"}, "key"),
        ({"kind": "box_stats", "value": "v", "by": "g", "levels": ["a"],
          "output": "outliers", "box_halfwidth": 0.2}, "box_halfwidth"),
    ],
)
def test_invalid_transform_rejected_on_construction_and_load(transform: dict, match: str) -> None:
    with pytest.raises(SpecValueError, match=match):
        nodes.TransformSpec.from_wire(transform)
    payload = _hist_payload()
    payload["layers"][0]["transforms"][0] = transform
    with pytest.raises(SpecValueError, match=match) as error:
        nodes.from_json(payload)
    assert "transforms[0]" in str(error.value)


# builder seam


def test_builder_rejects_non_transform_positionals() -> None:
    b = ff.Figure(_data(), id="bad")
    with pytest.raises(SpecValueError, match="not-a-transform"):
        b.add(ff.point(), "not-a-transform", x="value", y="value")
    with pytest.raises(SpecValueError, match="Rule"):
        b.add(ff.point(), ff.rule(), x="value", y="value")


@pytest.mark.parametrize(
    ("mark", "transforms", "channels", "match"),
    [
        (ff.line(), (), {"x": "value", "y": "value"}, "transform-bearing"),
        (
            ff.point(),
            (ff.smooth("loess", "value", "value"),),
            {"x": "x", "y": "smooth"},
            "Line",
        ),
        (
            ff.line(),
            (ff.smooth("loess", "value", "value"),),
            {"x": "x", "y": "smooth", "color": "group"},
            "unsplit",
        ),
    ],
)
def test_builder_rejects_ambiguous_path_id(
    mark,
    transforms: tuple,
    channels: dict,
    match: str,
) -> None:
    builder = ff.Figure(_data(), id="bad-path-id")
    with pytest.raises(SpecValueError, match=match):
        builder.add(mark, *transforms, path_id="fit", **channels)


def test_wire_contract_rejects_path_id_outside_one_transformed_line() -> None:
    payload = _hist_payload()
    payload["layers"][0]["path_id"] = "fit"
    with pytest.raises(SpecValueError, match=r"layers\[0\]\.path_id"):
        nodes.from_json(payload)
