import json
from collections.abc import Iterator
from pathlib import Path

import pytest

import finalfigure as ff
from finalfigure.spec import nodes
from finalfigure.spec.builder import FigureBuilder


EXACT = 0.12345678901234566


def _float_values(value: object) -> Iterator[float]:
    if isinstance(value, float):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from _float_values(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _float_values(child)


def _exact_builder() -> FigureBuilder:
    marks = (
        ff.point(
            r=EXACT,
            series_r={"series": EXACT},
            stroke_width=EXACT,
            opacity=EXACT,
        ),
        ff.bar(
            baseline=EXACT,
            size=EXACT,
            corner_radius=EXACT,
            fill_opacity=EXACT,
            stroke_opacity=EXACT,
        ),
        ff.text(content="label", dx=EXACT, dy=EXACT, size=EXACT, angle=EXACT),
        ff.line(
            width=EXACT,
            series_width={"series": EXACT},
            dash=(EXACT,),
            opacity=EXACT,
        ),
        ff.area(baseline=EXACT, fill_opacity=EXACT),
        ff.rule(width=EXACT, dash=(EXACT,), opacity=EXACT),
        ff.sig_bracket(
            hook=EXACT,
            width=EXACT,
            text="*",
            text_size=EXACT,
            text_dx=EXACT,
            text_dy=EXACT,
        ),
        ff.segment(width=EXACT, dash=(EXACT,), opacity=EXACT),
        ff.rect_xy(
            stroke_width=EXACT,
            corner_radius=EXACT,
            fill_opacity=EXACT,
            stroke_opacity=EXACT,
        ),
        ff.arc(radius=EXACT, stroke_width=EXACT, fill_opacity=EXACT),
    )
    builder = (
        ff.Figure(ff.InlineData(columns={}, dtypes={}), id="exact")
        .size(EXACT, EXACT, unit="pt")
        .frame(EXACT, EXACT, EXACT, EXACT)
        .scale(
            x=ff.linear(
                domain=(EXACT, EXACT),
                ticks=(EXACT,),
                tick_labels=("tick",),
            ).nice(EXACT),
            color=ff.sequential(
                domain=(EXACT, EXACT),
                range=("#000000", "#ffffff"),
                ticks=(EXACT,),
                tick_labels=("tick",),
            ),
            y=ff.log(
                domain=(EXACT, EXACT),
                ticks=(EXACT,),
                tick_labels=("tick",),
                minor_ticks=(EXACT,),
            ),
        )
        .guide(axis="x", label_angle=EXACT)
        .guide(axis="y", label_gap=EXACT, title_gap=EXACT, label_size=EXACT)
        .guide(grid="x", grid_dash=(EXACT,))
        .annotate(nodes.DirectLabel(text="label", from_layer=EXACT))
    )
    for index, mark in enumerate(marks):
        channels = {"x": ff.val(EXACT)} if index == 0 else {}
        builder = builder.add(mark, **channels)
    return builder


def test_saved_spec_preserves_authored_binary64_values(tmp_path) -> None:
    assert EXACT != round(EXACT, 3)
    direct = _exact_builder().to_json()

    point = direct["layers"][0]["mark"]
    bar = direct["layers"][1]["mark"]
    line = direct["layers"][3]["mark"]
    area = direct["layers"][4]["mark"]
    rule = direct["layers"][5]["mark"]
    segment = direct["layers"][7]["mark"]
    assert direct["size"] == {"w": EXACT, "h": EXACT, "unit": "pt"}
    assert direct["scales"]["color"]["domain"] == [EXACT, EXACT]
    assert direct["scales"]["color"]["ticks"] == [EXACT]
    assert point["series_r"] == {"series": EXACT}
    assert point["stroke_width"] == EXACT
    assert bar["baseline"] == EXACT
    assert bar["size"] == EXACT
    assert area["baseline"] == EXACT
    assert line["width"] == EXACT
    assert line["series_width"] == {"series": EXACT}
    assert rule["width"] == EXACT
    assert segment["width"] == EXACT
    assert all(value.hex() == EXACT.hex() for value in _float_values(direct))

    path = _exact_builder().save(tmp_path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    loaded = FigureBuilder.load(path).to_json()

    assert saved == direct
    assert loaded == direct
    assert all(value.hex() == EXACT.hex() for value in _float_values(saved))


def test_save_rejects_nonfinite_json(tmp_path: Path) -> None:
    nonfinite = float("nan")
    builder = ff.Figure({"x": [1.0]}, id="nonfinite").add(ff.point(), x="x", y=ff.val(nonfinite))

    with pytest.raises(ValueError, match="Out of range float values"):
        builder.save(tmp_path)

    assert not (tmp_path / "nonfinite" / "spec.json").exists()


@pytest.mark.parametrize("token", ("Infinity", "1e10000", '{"y":[3,4],"y":[30,40]}'))
def test_load_rejects_invalid_json_values(tmp_path: Path, token: str) -> None:
    path = tmp_path / "spec.json"
    path.write_text(f'{{"value": {token}}}', encoding="utf-8")

    with pytest.raises(ValueError, match="JSON"):
        FigureBuilder.load(path)


def test_constructor_channels_survive_intervening_builder_calls() -> None:
    data = ff.InlineData(
        columns={
            "x": (1.0,),
            "x2": (2.0,),
            "y": (3.0,),
            "series": ("A",),
        },
        dtypes={"x": "f64", "x2": "f64", "y": "f64", "series": "str"},
    )
    builder = (
        ff.Figure(data, id="defaults", x="x", y="y", color="series")
        .scale(x=ff.linear())
        .guide(axis="x", title="X")
        .theme("default")
        .size(4.0, 3.0)
        .frame(10.0, 10.0, 10.0, 10.0)
        .layout(ff.declared_panel(11.0, 11.0, 11.0, 11.0))
        .facet("series")
        .annotate(ff.direct_labels(text="series"))
        .add(ff.point())
        .add(ff.point(), x="x2")
    )

    layers = builder.to_json()["layers"]
    assert layers[0]["channels"] == {
        "x": {"field": "x"},
        "y": {"field": "y"},
        "color": {"field": "series"},
    }
    assert layers[1]["channels"] == {
        "x": {"field": "x2"},
        "y": {"field": "y"},
        "color": {"field": "series"},
    }


def test_zero_opacity_is_saved_and_differs_from_unset(tmp_path: Path) -> None:
    def plot(**style: float) -> FigureBuilder:
        return (
            ff.Figure({"x": [0.0, 1.0], "y": [1.0, 2.0]}, id="fade")
            .add(ff.area(**style), x="x", y="y")
        )

    hidden, unset = plot(fill_opacity=0), plot()
    assert hidden.to_json()["layers"][0]["mark"]["fill_opacity"] == 0
    assert "fill_opacity" not in unset.to_json()["layers"][0]["mark"]
    assert 'fill-opacity="0"' in ff.to_svg(hidden)
    assert 'fill-opacity="0"' not in ff.to_svg(unset)
    assert ff.to_svg(FigureBuilder.load(hidden.save(tmp_path))) == ff.to_svg(hidden)


def test_the_name_of_an_area_does_not_save_a_column_of_that_name() -> None:
    data = {"x": [1, 2], "y": [1, 2], "notes": ["private", "text"]}
    line = ff.Figure(data).add(ff.line(), x="x", y="y")
    assert "private" not in str(line.add(ff.area(), x="x", y="y", key="notes").to_json())


def test_an_older_text_baseline_is_ignored_as_before() -> None:
    note = ff.text(content="note")
    plot = ff.Figure({"x": [1.0, 2.0], "y": [1.0, 2.0]}).add(ff.point(), x="x", y="y").add(
        note, x=ff.val(1.5), y=ff.val(1.8))
    wire = json.loads(json.dumps(plot.spec().to_wire()).replace('"content": "note"', '"baseline": "bottom", "content": "note"'))
    assert wire != plot.spec().to_wire()
    assert ff.resolve(nodes.from_json(wire)).to_json() == plot.resolve().to_json()
