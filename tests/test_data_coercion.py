"""Common Python table shapes canonicalize into deterministic InlineData."""

import datetime
import math
from pathlib import Path

import pytest

import finalfigure as ff
from finalfigure.spec.coerce import coerce_data
from finalfigure.resolve import ResolveError
from finalfigure.spec.validate import SpecValueError


def test_column_mapping_is_inferred_at_authoring_time() -> None:
    spec = ff.Figure(
        {
            "id": ["a", "b"],
            "count": [1, 2],
            "value": [0.25, 0.75],
            "flag": [True, False],
        }
    ).spec()

    assert spec.data == ff.InlineData(
        columns={
            "id": ("a", "b"),
            "count": (1, 2),
            "value": (0.25, 0.75),
            "flag": ("True", "False"),
        },
        dtypes={"id": "str", "count": "i64", "value": "f64", "flag": "str"},
    )


def test_row_mappings_are_transposed_in_first_row_order() -> None:
    spec = ff.Figure(
        [{"name": "a", "x": 1}, {"name": "b", "x": 2}]
    ).spec()

    assert tuple(spec.data.columns) == ("name", "x")
    assert spec.data.columns == {"name": ("a", "b"), "x": (1, 2)}


def test_dataframe_duck_type_needs_no_runtime_pandas_dependency() -> None:
    class Frame:
        columns = ("x", "y")

        def to_dict(self, *, orient: str) -> dict[str, list[float]]:
            assert orient == "list"
            return {"x": [1.0, 2.0], "y": [3.0, 4.0]}

    spec = ff.Figure(Frame()).spec()
    assert spec.data.dtypes == {"x": "f64", "y": "f64"}


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({}, "mapping must contain at least one column"),
        ({"x": 1}, "column 'x' must be an iterable"),
        ({"x": []}, "column 'x' is empty"),
        ({"": [1]}, "column names must be non-empty strings"),
        ([1], "sequence data must contain row mappings"),
        ([{}], "row mappings must contain at least one column"),
        ({"x": [1, 2], "y": [3]}, "unequal lengths"),
        ([{"x": 1}, {"y": 2}], "different columns"),
    ],
)
def test_invalid_table_shapes_fail_through_the_public_builder(
    data: object, message: str
) -> None:
    with pytest.raises(SpecValueError, match=message):
        ff.Figure(data)


def test_duplicate_dataframe_columns_fail_before_conversion() -> None:
    class Frame:
        columns = ("x", "x")

        def to_dict(self, *, orient: str) -> dict[str, list[int]]:
            raise AssertionError("converting to a dict would lose a column")

    with pytest.raises(SpecValueError, match="duplicate data column name 'x'"):
        ff.Figure(Frame())


def test_dataframe_conversion_type_error_is_wrapped() -> None:
    class Frame:
        columns = ("x",)

        def to_dict(self, *, orient: str) -> dict[str, list[int]]:
            raise TypeError("unsupported orientation")

    with pytest.raises(SpecValueError, match="could not convert Frame") as exc_info:
        ff.Figure(Frame())

    assert isinstance(exc_info.value.__cause__, TypeError)


@pytest.mark.parametrize(("values", "message"), [
    ([1.0, None], "missing values"),
    ([1.0, math.inf], "non-finite"),
    ([1.0, math.nan], "missing values"),
    (["a", math.nan], "missing values"),
    ([1, "two"], "holds int, str"),
    ([datetime.datetime(2026, 1, day, tzinfo=datetime.UTC) for day in (1, 2)], "has a time zone"),
])
def test_only_a_column_the_figure_uses_has_to_be_drawable(values: list[object], message: str) -> None:
    table = ff.Figure({"x": [1.0, 2.0], "y": [3.0, 4.0], "spare": values}, id="t")
    plain = ff.Figure({"x": [1.0, 2.0], "y": [3.0, 4.0]}, id="t").add(ff.point(), x="x", y="y")
    drawn = table.add(ff.point(), x="x", y="y")
    assert drawn.to_svg() == plain.to_svg()
    assert drawn.to_json() == plain.to_json()
    for used in (table.add(ff.point(), x="x", y="spare"), table.add(ff.point(), x="x", y="y", key="spare"),
                 table.add(ff.bar(), ff.bin("spare"))):
        with pytest.raises(ResolveError) as exc_info:
            used.to_svg()
        assert "'spare'" in str(exc_info.value.__cause__) and message in str(exc_info.value.__cause__)
        with pytest.raises(SpecValueError, match=message):
            used.to_json()


def test_the_name_of_a_reference_line_is_not_a_column() -> None:
    table = {"x": [1.0, 2.0], "y": [1.0, 2.0], "cutoff": ["Ann", None]}
    plot = (ff.Figure(table, id="t").add(ff.point(), x="x", y="y")
            .add(ff.rule(), key="cutoff", y=ff.val(1.5)))
    assert list(plot.to_json()["data"]["columns"]) == ["x", "y"]


def test_a_chained_transform_does_not_claim_a_column_of_the_table() -> None:
    values = [1.0, 2.0, 2.5, 4.0, 4.2, 6.0]
    plots = [
        ff.Figure({"v": values, name: [None] * 6}, id="t").add(
            ff.line(), ff.bin("v", count=3), ff.regress("bin_start", "count"), x="bin_start", y="count",
        ).to_json()
        for name in ("spare", "count")
    ]
    assert plots[0] == plots[1]
    assert list(plots[0]["data"]["columns"]) == ["v"]


def test_a_saved_figure_leaves_out_columns_it_does_not_use(tmp_path: Path) -> None:
    table = {"dose": [1.0, 2.0], "response": [3.0, 4.0], "patient": ["Ann Example", "Bo Example"]}
    plot = ff.Figure(table, id="t").size(3, 3).add(ff.point(), x="dose", y="response")
    page = ff.page(size="letter", id="page").row([plot], widths=[3.0], height=3.0)
    for figure in (plot, page, ff.compose([[plot]], id="composed")):
        saved = figure.save_spec(tmp_path)
        assert "Example" not in saved.read_text()
        assert type(figure).load(saved).to_svg() == figure.to_svg()


def test_explicit_inline_columns_must_have_equal_lengths() -> None:
    with pytest.raises(ff.SpecValueError, match="InlineData columns must have equal lengths"):
        ff.InlineData(columns={"x": (1.0,), "y": (3.0, 4.0)}, dtypes={"x": "f64", "y": "f64"})


@pytest.mark.parametrize(("values", "texts"), [
    ([datetime.date(2026, 1, 1), datetime.date(2026, 1, 2)], ("2026-01-01", "2026-01-02")),
    ([datetime.datetime(2026, 1, 1), datetime.datetime(2026, 1, 2)], ("2026-01-01", "2026-01-02")),
    ([datetime.datetime(2026, 1, 1, 6), datetime.datetime(2026, 1, 2)], ("2026-01-01T06:00:00", "2026-01-02T00:00:00")),
])
def test_dates_become_text(values: list[object], texts: tuple[str, ...]) -> None:
    assert coerce_data({"d": values}).columns["d"] == texts


def test_a_table_of_every_column_does_not_leave_one_out() -> None:
    with pytest.raises(ValueError, match="data column 'v' contains missing values"):
        ff.table({"g": ["a", "b"], "v": [1.0, None]})
