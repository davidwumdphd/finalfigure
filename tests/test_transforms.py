"""Transform results, derived keys and order-independent grouping."""

import math

import pytest

from finalfigure.spec.data import Column, Table
from finalfigure.spec.nodes import (
    Aggregate,
    Bin,
    BoxStats,
    Density,
    Regress,
    Sina,
    Smooth,
    TransformSpec,
)
from finalfigure.spec.transforms import default_key_column, run_transforms


def _table(columns: dict[str, tuple], dtypes: dict[str, str]) -> Table:
    cols = tuple(
        Column(name=name, dtype=dtypes[name], values=tuple(values))
        for name, values in columns.items()
    )
    n = len(cols[0].values) if cols else 0
    return Table(columns=cols, keys=(None,) * n, n=n)


def _col(table: Table, name: str) -> tuple:
    return table.column(name).values


def test_unknown_transform_subclass_raises_naming_it() -> None:
    class Mystery(TransformSpec):
        pass

    t = _table({"v": (1.0, 2.0)}, {"v": "f64"})
    with pytest.raises(TypeError, match="Mystery"):
        run_transforms(t, (Mystery(),))


def test_bin_output_columns_dtypes_and_order() -> None:
    t = _table({"v": (0.2, 0.4, 0.45, 1.1, 1.6, 1.7, 2.2)}, {"v": "f64"})
    out = run_transforms(t, (Bin(field="v", width=0.5, start=0.0),))
    assert [(c.name, c.dtype) for c in out.columns] == [
        ("bin_start", "f64"),
        ("bin_end", "f64"),
        ("count", "i64"),
        ("zero", "f64"),
    ]
    assert _col(out, "bin_start") == (0.0, 0.5, 1.0, 1.5, 2.0)
    assert _col(out, "bin_end") == (0.5, 1.0, 1.5, 2.0, 2.5)
    # Empty interior bin (0.5, 1.0) stays in the output with count 0.
    assert _col(out, "count") == (3, 0, 1, 2, 1)
    assert all(isinstance(c, int) for c in _col(out, "count"))
    assert _col(out, "zero") == (0.0, 0.0, 0.0, 0.0, 0.0)
    assert out.n == 5
    assert out.keys == (None,) * 5


def test_bin_explicit_count_realizes_exactly_count_bins() -> None:
    t = _table({"v": (0, 1, 2, 3)}, {"v": "i64"})
    out = run_transforms(t, (Bin(field="v", count=3),))
    assert out.n == 3
    assert _col(out, "bin_start") == (0.0, 1.0, 2.0)
    assert _col(out, "bin_end") == (1.0, 2.0, 3.0)
    # v == last edge clamps into the last bin.
    assert _col(out, "count") == (1, 1, 2)


def test_bin_default_keeps_an_exact_step() -> None:
    t = _table({"v": (0.0, 1.0)}, {"v": "f64"})
    out = run_transforms(t, (Bin(field="v"),))
    assert _col(out, "bin_start") == (-0.25, 0.25, 0.75)
    assert _col(out, "bin_end") == (0.25, 0.75, 1.25)
    assert _col(out, "count") == (1, 0, 1)


def test_bin_non_numeric_dtype_raises() -> None:
    t = _table({"v": ("a", "b")}, {"v": "str"})
    with pytest.raises(ValueError, match="numeric"):
        run_transforms(t, (Bin(field="v", width=1.0),))


def _agg_table() -> Table:
    return _table(
        {
            "group": ("b", "a", "a", "c", "b", "a"),
            "value": (2.0, 1.0, 3.0, 5.0, 4.0, 2.0),
        },
        {"group": "str", "value": "f64"},
    )


def test_aggregate_every_op_exact() -> None:
    out = run_transforms(
        _agg_table(),
        (
            Aggregate(
                by="group",
                fields=["value"] * 6,
                ops=["mean", "median", "sum", "count", "min", "max"],
            ),
        ),
    )
    assert [c.name for c in out.columns] == [
        "group", "mean_value", "median_value", "sum_value", "count_value",
        "min_value", "max_value",
    ]
    assert _col(out, "group") == ("a", "b", "c")
    assert out.column("mean_value").dtype == "f64"
    assert _col(out, "mean_value") == (2.0, 3.0, 5.0)
    # a = [1, 2, 3] -> 2.0 (odd n); b = [2, 4] -> type-7 tie midpoint 3.0.
    assert _col(out, "median_value") == (2.0, 3.0, 5.0)
    assert _col(out, "sum_value") == (6.0, 6.0, 5.0)
    assert _col(out, "count_value") == (3, 2, 1)
    assert out.column("count_value").dtype == "i64"
    assert _col(out, "min_value") == (1.0, 2.0, 5.0)
    assert _col(out, "max_value") == (3.0, 4.0, 5.0)


def test_aggregate_median_type7_even_interpolation() -> None:
    t = _table(
        {"g": ("a",) * 4, "v": (1.0, 2.0, 10.0, 4.0)},
        {"g": "str", "v": "f64"},
    )
    out = run_transforms(t, (Aggregate(by="g", fields=["v"], ops=["median"]),))
    # sorted [1, 2, 4, 10]; h = 1.5 -> 2 + 0.5 * (4 - 2) = 3.0.
    assert _col(out, "median_v") == (3.0,)


def test_aggregate_i64_rounds_only_after_reduction() -> None:
    t = _table({"g": ("a", "a"), "v": (2**53 + 1, -(2**53))}, {"g": "str", "v": "i64"})
    ops = ["sum", "mean", "median"]
    out = run_transforms(t, (Aggregate(by="g", fields=["v"] * 3, ops=ops),))
    assert [c.values for c in out.columns[1:]] == [(1.0,), (0.5,), (0.5,)]


def test_aggregate_count_allows_str_field() -> None:
    t = _table({"g": ("a", "a", "b")}, {"g": "str"})
    out = run_transforms(t, (Aggregate(by="g", fields=["g"], ops=["count"]),))
    assert _col(out, "count_g") == (2, 1)


def test_aggregate_numeric_op_on_str_field_raises() -> None:
    t = _table(
        {"g": ("a", "b"), "s": ("x", "y")}, {"g": "str", "s": "str"}
    )
    with pytest.raises(ValueError, match="numeric"):
        run_transforms(t, (Aggregate(by="g", fields=["s"], ops=["mean"]),))


def test_aggregate_missing_by_column_raises() -> None:
    t = _table({"v": (1.0,)}, {"v": "f64"})
    with pytest.raises(ValueError, match="absent"):
        run_transforms(t, (Aggregate(by="absent", fields=["v"], ops=["mean"]),))


def test_aggregate_non_finite_by_value_raises() -> None:
    t = _table(
        {"g": (1.0, float("nan")), "v": (1.0, 2.0)},
        {"g": "f64", "v": "f64"},
    )
    with pytest.raises(ValueError, match="non-finite"):
        run_transforms(t, (Aggregate(by="g", fields=["v"], ops=["mean"]),))


def test_aggregate_numeric_by_sorts_numerically() -> None:
    t = _table(
        {"g": (10, 2, 10, 2), "v": (1.0, 2.0, 3.0, 4.0)},
        {"g": "i64", "v": "f64"},
    )
    out = run_transforms(t, (Aggregate(by="g", fields=["v"], ops=["mean"]),))
    # Numeric order [2, 10], NOT lexical ["10", "2"].
    assert _col(out, "g") == (2, 10)
    assert out.column("g").dtype == "i64"
    assert _col(out, "mean_v") == (3.0, 2.0)


def test_aggregate_f64_by_normalizes_negative_zero() -> None:
    t = _table(
        {"g": (-0.0, 0.0, 1.0), "v": (1.0, 3.0, 5.0)},
        {"g": "f64", "v": "f64"},
    )
    out = run_transforms(t, (Aggregate(by="g", fields=["v"], ops=["mean"]),))
    # -0.0 and 0.0 are ONE group whose emitted value spells "0.0" regardless of
    # row order (the pinned signed-zero policy).
    assert _col(out, "g") == (0.0, 1.0)
    assert math.copysign(1.0, _col(out, "g")[0]) == 1.0
    assert _col(out, "mean_v") == (2.0, 5.0)


def test_aggregate_duplicate_output_column_raises() -> None:
    t = _agg_table()
    with pytest.raises(ValueError, match="mean_value"):
        run_transforms(
            t,
            (Aggregate(by="group", fields=["value"] * 2, ops=["mean"] * 2),),
        )


def test_aggregate_output_column_colliding_with_by_raises() -> None:
    t = _table(
        {"mean_v": ("a", "b"), "v": (1.0, 2.0)},
        {"mean_v": "str", "v": "f64"},
    )
    with pytest.raises(ValueError, match="mean_v"):
        run_transforms(t, (Aggregate(by="mean_v", fields=["v"], ops=["mean"]),))


def test_aggregate_row_permutation_invariant_bit_level() -> None:
    columns = {
        "group": ("b", "a", "a", "c", "b", "a"),
        "value": (2.5, 1.25, 3.75, 5.5, 4.25, 2.125),
    }
    dtypes = {"group": "str", "value": "f64"}
    perm = (5, 3, 0, 4, 2, 1)
    permuted = {
        name: tuple(values[i] for i in perm) for name, values in columns.items()
    }
    spec = Aggregate(
        by="group", fields=["value"] * 3, ops=["mean", "sum", "median"]
    )
    a = run_transforms(_table(columns, dtypes), (spec,))
    b = run_transforms(_table(permuted, dtypes), (spec,))
    assert a == b


def _regress_table(offset: int = 0) -> Table:
    return _table(
        {"dose": tuple(offset + i for i in range(4)), "response": (1.0, 2.0, 1.5, 3.5)},
        {"dose": "i64", "response": "f64"},
    )


def test_regress_line_output_shape_and_values() -> None:
    out = run_transforms(
        _regress_table(), (Regress(x="dose", y="response"),)
    )
    assert [(c.name, c.dtype) for c in out.columns] == [
        ("x", "f64"), ("fit", "f64")
    ]
    assert _col(out, "x") == (0.0, 3.0)
    assert _col(out, "fit") == pytest.approx((0.95, 3.05), abs=1e-15)
    assert out.keys == (None, None)
    assert out.n == 2


def test_regress_band_output_shape_grid_and_values() -> None:
    out = run_transforms(
        _regress_table(),
        (Regress(x="dose", y="response", output="band", grid_count=4),),
    )
    assert [(c.name, c.dtype) for c in out.columns] == [
        ("x", "f64"),
        ("fit", "f64"),
        ("ci_lo", "f64"),
        ("ci_hi", "f64"),
    ]
    assert _col(out, "x") == (0.0, 1.0, 2.0, 3.0)
    assert _col(out, "fit") == pytest.approx(
        (0.95, 1.65, 2.35, 3.05), abs=1e-15
    )
    assert _col(out, "ci_lo") == pytest.approx(
        (-1.6583445973378126, -0.05756236511851953,
         0.6424376348814804, 0.44165540266218706),
        abs=1e-12,
    )
    assert _col(out, "ci_hi") == pytest.approx(
        (3.558344597337813, 3.35756236511852,
         4.057562365118519, 5.658344597337813),
        abs=1e-12,
    )
    assert out.keys == (None,) * 4


def test_regress_line_and_band_invariant_to_large_x_offset() -> None:
    for transform in (
        Regress(x="dose", y="response"),
        Regress(x="dose", y="response", output="band", grid_count=4),
    ):
        baseline = run_transforms(_regress_table(), (transform,))
        shifted = run_transforms(_regress_table(2**52), (transform,))
        assert shifted.columns[1:] == baseline.columns[1:]


def test_regress_rejects_bad_data() -> None:
    with pytest.raises(ValueError, match="missing"):
        run_transforms(_regress_table(), (Regress(x="missing", y="response"),))
    strings = _table(
        {"x": ("a", "b"), "y": (1.0, 2.0)}, {"x": "str", "y": "f64"}
    )
    with pytest.raises(ValueError, match="numeric"):
        run_transforms(strings, (Regress(x="x", y="y"),))
    with pytest.raises(ValueError, match="at least 2"):
        run_transforms(
            _table({"x": (1.0,), "y": (2.0,)}, {"x": "f64", "y": "f64"}),
            (Regress(x="x", y="y"),),
        )
    with pytest.raises(ValueError, match="zero variance"):
        run_transforms(
            _table(
                {"x": (1.0, 1.0), "y": (2.0, 3.0)},
                {"x": "f64", "y": "f64"},
            ),
            (Regress(x="x", y="y"),),
        )
    with pytest.raises(ValueError, match="at least 3"):
        run_transforms(
            _table(
                {"x": (0.0, 1.0), "y": (2.0, 3.0)},
                {"x": "f64", "y": "f64"},
            ),
            (Regress(x="x", y="y", output="band"),),
        )


def _smooth_table() -> Table:
    return _table(
        {
            "x": (3.0, 1.0, 2.0, 2.0),
            "y": (30.0, 10.0, 20.0, 22.0),
            "id": ("d", "a", "c", "b"),
        },
        {"x": "f64", "y": "f64", "id": "str"},
    )


def test_smooth_rolling_output_shape_order_and_values() -> None:
    out = run_transforms(
        _smooth_table(),
        (Smooth(method="rolling", x="x", y="y", window=3, key="id"),),
    )
    assert [(c.name, c.dtype) for c in out.columns] == [
        ("x", "f64"),
        ("value", "f64"),
        ("smooth", "f64"),
        ("source_key", "str"),
    ]
    assert _col(out, "x") == (1.0, 2.0, 2.0, 3.0)
    assert _col(out, "value") == (10.0, 22.0, 20.0, 30.0)
    assert _col(out, "smooth") == (16.0, 52.0 / 3.0, 24.0, 25.0)
    assert _col(out, "source_key") == ("a", "b", "c", "d")
    assert out.keys == (None,) * 4


def test_smooth_rolling_synthesizes_keys_and_replaces_table() -> None:
    out = run_transforms(
        _table(
            {"x": (2.0, 1.0, 1.0), "y": (8.0, 4.0, 4.0), "unused": (1, 2, 3)},
            {"x": "f64", "y": "f64", "unused": "i64"},
        ),
        (Smooth(method="rolling", x="x", y="y", window=1),),
    )
    assert [c.name for c in out.columns] == ["x", "value", "smooth", "source_key"]
    assert _col(out, "source_key") == ("1.0/4.0/0", "1.0/4.0/1", "2.0/8.0/0")


def test_smooth_loess_output_shape_and_exact_line() -> None:
    out = run_transforms(
        _table(
            {"x": (3, 0, 2, 1), "y": (7, 1, 5, 3)},
            {"x": "i64", "y": "i64"},
        ),
        (Smooth(method="loess", x="x", y="y", span=1.0),),
    )
    assert [(c.name, c.dtype) for c in out.columns] == [
        ("x", "f64"), ("smooth", "f64")
    ]
    assert _col(out, "x") == (0.0, 1.0, 2.0, 3.0)
    assert _col(out, "smooth") == pytest.approx((1.0, 3.0, 5.0, 7.0))


def test_smooth_rejects_bad_data() -> None:
    with pytest.raises(ValueError, match="missing"):
        run_transforms(_smooth_table(), (Smooth(method="loess", x="missing", y="y"),))
    strings = _table({"x": ("a", "b"), "y": (1.0, 2.0)}, {"x": "str", "y": "f64"})
    with pytest.raises(ValueError, match="numeric"):
        run_transforms(strings, (Smooth(method="loess", x="x", y="y"),))
    with pytest.raises(ValueError, match="duplicate.*id"):
        run_transforms(
            _table(
                {"x": (1.0, 2.0), "y": (2.0, 3.0), "id": ("a", "a")},
                {"x": "f64", "y": "f64", "id": "str"},
            ),
            (Smooth(method="rolling", x="x", y="y", key="id"),),
        )


def _reverse(table: Table) -> Table:
    return _table(
        {c.name: c.values[::-1] for c in table.columns},
        {c.name: c.dtype for c in table.columns},
    )


def test_smooth_row_permutation_invariant_bit_level() -> None:
    table = _smooth_table()
    permuted = _reverse(table)
    for transform in (
        Smooth(method="rolling", x="x", y="y", window=3, key="id"),
        Smooth(method="loess", x="x", y="y", span=0.75),
    ):
        assert run_transforms(table, (transform,)) == run_transforms(
            permuted, (transform,)
        )


def _density_table() -> Table:
    return _table(
        {
            "value": (0.0, 1.0, 10.0, 11.0),
            "group": ("a", "a", "b", "b"),
        },
        {"value": "f64", "group": "str"},
    )


def test_density_violin_edges_filter_and_normalize_per_level() -> None:
    out = run_transforms(
        _density_table(),
        (
            Density(
                field="value",
                bandwidth=1.0,
                grid=[0.0, 1.0, 3.0],
                output="violin_edges",
                by="group",
                level="a",
                center=2.0,
                halfwidth=0.4,
            ),
        ),
    )
    assert [(c.name, c.dtype) for c in out.columns] == [
        ("value", "f64"), ("pos_lo", "f64"), ("pos_hi", "f64")
    ]
    assert _col(out, "value") == (0.0, 0.5, 1.0)
    assert _col(out, "pos_lo")[1] == pytest.approx(1.6)
    assert _col(out, "pos_hi")[1] == pytest.approx(2.4)
    assert out.keys == (None,) * 3


def test_density_violin_named_group_errors() -> None:
    with pytest.raises(ValueError, match="absent"):
        run_transforms(
            _density_table(),
            (
                Density(
                    field="value", output="violin_edges", by="group", level="z"
                ),
            ),
        )
    one = _table(
        {"value": (1.0, 2.0), "group": ("a", "b")},
        {"value": "f64", "group": "str"},
    )
    with pytest.raises(ValueError, match=r"level 'a'.*1 row.*need >= 2"):
        run_transforms(
            one,
            (
                Density(
                    field="value", output="violin_edges", by="group", level="a"
                ),
            ),
        )


def test_density_rejects_bad_data() -> None:
    with pytest.raises(ValueError, match="missing"):
        run_transforms(_density_table(), (Density(field="missing"),))
    strings = _table({"value": ("a", "b")}, {"value": "str"})
    with pytest.raises(ValueError, match="numeric"):
        run_transforms(strings, (Density(field="value"),))


def test_density_row_permutation_invariant_bit_level() -> None:
    table = _density_table()
    reversed_table = _reverse(table)
    for transform in (
        Density(field="value", bandwidth=1.0, grid=[-1.0, 12.0, 19.0]),
        Density(
            field="value",
            bandwidth=1.0,
            grid=[0.0, 1.0, 7.0],
            output="violin_edges",
            by="group",
            level="a",
        ),
    ):
        assert run_transforms(table, (transform,)) == run_transforms(
            reversed_table, (transform,)
        )


def _box_table() -> Table:
    return _table(
        {
            "value": (1.0, 2.0, 3.0, 4.0, 100.0, 2.0, 3.0, 4.0, 5.0, 6.0),
            "group": ("a", "a", "a", "a", "a", "b", "b", "b", "b", "b"),
            "id": tuple(f"r{i}" for i in range(10)),
        },
        {"value": "f64", "group": "str", "id": "str"},
    )


def test_box_stats_output_shape_values_and_component_keys() -> None:
    out = run_transforms(
        _box_table(), (BoxStats(value="value", by="group", levels=["a", "b"]),)
    )
    assert [(c.name, c.dtype) for c in out.columns] == [
        ("level", "str"), ("center", "f64"), ("x_lo", "f64"),
        ("x_hi", "f64"), ("q1", "f64"), ("median", "f64"),
        ("q3", "f64"), ("lo", "f64"), ("hi", "f64"),
        ("key_median", "str"), ("key_whisker_lo", "str"),
        ("key_whisker_hi", "str"),
    ]
    assert _col(out, "level") == ("a", "b")
    assert _col(out, "center") == (0.0, 1.0)
    assert _col(out, "x_lo") == (-0.3, 0.7)
    assert _col(out, "x_hi") == (0.3, 1.3)
    assert _col(out, "q1") == (2.0, 3.0)
    assert _col(out, "median") == (3.0, 4.0)
    assert _col(out, "q3") == (4.0, 5.0)
    assert _col(out, "lo") == (1.0, 2.0)
    assert _col(out, "hi") == (4.0, 6.0)
    assert _col(out, "key_median") == ("median/a", "median/b")
    assert _col(out, "key_whisker_lo") == ("whisker_lo/a", "whisker_lo/b")
    assert _col(out, "key_whisker_hi") == ("whisker_hi/a", "whisker_hi/b")


def test_box_stats_outliers_synthesized_and_declared_keys() -> None:
    synthesized = run_transforms(
        _box_table(),
        (BoxStats(value="value", by="group", levels=["a", "b"], output="outliers"),),
    )
    assert [(c.name, c.dtype) for c in synthesized.columns] == [
        ("level", "str"), ("center", "f64"), ("value", "f64"),
        ("source_key", "str"),
    ]
    assert _col(synthesized, "level") == ("a",)
    assert _col(synthesized, "center") == (0.0,)
    assert _col(synthesized, "value") == (100.0,)
    assert _col(synthesized, "source_key") == ("a/100.0/0",)

    declared = run_transforms(
        _box_table(),
        (
            BoxStats(
                value="value", by="group", levels=["a", "b"],
                output="outliers", key="id",
            ),
        ),
    )
    assert _col(declared, "source_key") == ("r4",)


def test_box_stats_zero_outliers_table_is_legal() -> None:
    table = _table(
        {"value": (1.0, 2.0, 3.0, 4.0), "group": ("a",) * 4},
        {"value": "f64", "group": "str"},
    )
    out = run_transforms(
        table,
        (BoxStats(value="value", by="group", levels=["a"], output="outliers"),),
    )
    assert out.n == 0
    assert out.keys == ()
    assert all(column.values == () for column in out.columns)


def test_box_stats_rejects_level_and_key_contract_errors() -> None:
    with pytest.raises(ValueError, match="observed level.*absent"):
        run_transforms(
            _box_table(), (BoxStats(value="value", by="group", levels=["a"]),)
        )
    with pytest.raises(ValueError, match="zero rows"):
        run_transforms(
            _box_table(),
            (BoxStats(value="value", by="group", levels=["a", "b", "c"]),),
        )
    duplicate_keys = _table(
        {
            "value": (1.0, 2.0), "group": ("a", "a"), "id": ("same", "same")
        },
        {"value": "f64", "group": "str", "id": "str"},
    )
    with pytest.raises(ValueError, match="duplicate"):
        run_transforms(
            duplicate_keys,
            (
                BoxStats(
                    value="value", by="group", levels=["a"],
                    output="outliers", key="id",
                ),
            ),
        )


def test_box_stats_row_permutation_invariant_bit_level() -> None:
    table = _box_table()
    reverse = _reverse(table)
    for transform in (
        BoxStats(value="value", by="group", levels=["a", "b"]),
        BoxStats(
            value="value", by="group", levels=["a", "b"], output="outliers"
        ),
        BoxStats(
            value="value", by="group", levels=["a", "b"],
            output="outliers", key="id",
        ),
    ):
        assert run_transforms(table, (transform,)) == run_transforms(
            reverse, (transform,)
        )


def test_chain_executes_left_to_right() -> None:
    # Bin, then Aggregate over the BIN OUTPUT (each stage consumes the previous).
    t = _table({"v": (0.1, 0.2, 0.9, 1.1, 1.4)}, {"v": "f64"})
    out = run_transforms(
        t,
        (
            Bin(field="v", width=1.0, start=0.0),
            Aggregate(by="count", fields=["bin_start"], ops=["min"]),
        ),
    )
    assert [c.name for c in out.columns] == ["count", "min_bin_start"]
    assert _col(out, "count") == (2, 3)
    assert _col(out, "min_bin_start") == (1.0, 0.0)


def test_default_key_columns() -> None:
    assert default_key_column(Bin(field="v")) == "bin_start"
    assert default_key_column(
        Aggregate(by="group", fields=["v"], ops=["mean"])
    ) == "group"
    assert default_key_column(Regress(x="x", y="y")) == "x"
    assert default_key_column(Smooth(method="loess", x="x", y="y")) == "x"
    assert default_key_column(
        Smooth(method="rolling", x="x", y="y")
    ) == "source_key"
    assert default_key_column(Density(field="v")) == "x"
    assert default_key_column(
        Density(field="v", output="violin_edges", by="g", level="a")
    ) == "value"
    assert default_key_column(
        BoxStats(value="v", by="g", levels=["a"])
    ) == "level"
    assert default_key_column(
        BoxStats(value="v", by="g", levels=["a"], output="outliers")
    ) == "source_key"

    class Mystery(TransformSpec):
        pass

    with pytest.raises(TypeError, match="Mystery"):
        default_key_column(Mystery())


def test_number_groups_match_their_level_names() -> None:
    table = _table({"arm": (1, 1, 2, 2), "v": (1.0, 2.0, 3.0, 5.0)}, {"arm": "i64", "v": "f64"})
    boxes = run_transforms(table, [BoxStats(value="v", by="arm", levels=["1", "2"])])
    assert boxes.column("median").values == (1.5, 4.0)
    run_transforms(table, [Density(field="v", output="violin_edges", by="arm", level="2")])


def _sina(rows: list[tuple[float, str, str]], **options: object) -> Table:
    value, group, ident = zip(*rows, strict=True)
    table = _table({"value": value, "group": group, "id": ident}, {"value": "f64", "group": "str", "id": "str"})
    return run_transforms(table, (Sina(value="value", by="group", levels=["a", "b"], **options),))


def test_sina_keeps_every_value_and_is_widest_where_values_are_dense() -> None:
    dense = [(10 + i / 100, "a", f"d{i}") for i in range(60)]
    rows = [*dense, (4.0, "a", "low"), (16.0, "a", "high"), (3.0, "b", "p"), (3.0, "b", "q"), (3.0, "b", "r")]
    out = _sina(rows, halfwidth=0.4, key="id")

    places = dict(zip(_col(out, "source_key"), _col(out, "place"), strict=True))
    assert sorted(zip(_col(out, "value"), _col(out, "level"), _col(out, "source_key"), strict=True)) == sorted(rows)
    assert 0.35 < max(abs(places[key]) for _, _, key in dense) <= 0.4
    assert abs(places["low"]) < 0.05 and abs(places["high"]) < 0.05
    assert len({places[key] for key in "pqr"}) == 3  # equal values do not hide one another
    assert all(0.6 <= places[key] <= 1.4 for key in "pqr")
    again = _sina(rows[::-1], halfwidth=0.4, key="id")
    assert again.columns[:-1] == out.columns[:-1]
    for table, data in ((out, rows), (again, rows[::-1])):
        assert [data[row][2] for row in _col(table, "row")] == list(_col(table, "source_key"))


def test_sina_takes_one_value_and_names_a_missing_group() -> None:
    out = _sina([(1.0, "a", "x"), (2.0, "b", "y")])

    assert _col(out, "place") == (0.0, 1.0)
    with pytest.raises(ValueError, match="Sina declared level 'b' has zero rows"):
        _sina([(1.0, "a", "x")])
