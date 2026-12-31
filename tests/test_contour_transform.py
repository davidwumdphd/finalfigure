"""Deterministic marching-squares execution for ``ContourTransform``."""

from __future__ import annotations

import math

import pytest

import finalfigure as ff
from finalfigure.contour import contour_table
from finalfigure.spec.data import Column, Table


def _table(columns: dict[str, tuple], dtypes: dict[str, str]) -> Table:
    n = len(next(iter(columns.values()))) if columns else 0
    return Table(
        columns=tuple(
            Column(name=name, dtype=dtypes[name], values=tuple(values))
            for name, values in columns.items()
        ),
        keys=(None,) * n,
        n=n,
    )


def _grid(
    xs: tuple[float | int, ...],
    ys: tuple[float | int, ...],
    z,
    *,
    dtypes: tuple[str, str, str] = ("f64", "f64", "f64"),
) -> Table:
    rows = tuple((x, y, z(x, y)) for y in ys for x in xs)
    return _table(
        {
            "x": tuple(row[0] for row in rows),
            "y": tuple(row[1] for row in rows),
            "z": tuple(row[2] for row in rows),
        },
        {"x": dtypes[0], "y": dtypes[1], "z": dtypes[2]},
    )


def _contour(table: Table, levels: tuple[float, ...]) -> Table:
    return contour_table(
        table,
        ff.contour(x="x", y="y", z="z", levels=levels),
    )


def _col(table: Table, name: str) -> tuple:
    return table.column(name).values


def _paths(table: Table) -> dict[str, tuple[tuple[float, float], ...]]:
    grouped: dict[str, list[tuple[float, float]]] = {}
    for x, y, path in zip(
        _col(table, "x"), _col(table, "y"), _col(table, "path"), strict=True
    ):
        grouped.setdefault(path, []).append((x, y))
    return {key: tuple(value) for key, value in grouped.items()}


def test_planar_field_emits_one_ordered_open_path() -> None:
    out = _contour(
        _grid((0.0, 1.0, 2.0), (0.0, 1.0, 2.0), lambda x, y: x + y),
        (1.5,),
    )
    assert [(column.name, column.dtype) for column in out.columns] == [
        ("x", "f64"),
        ("y", "f64"),
        ("level_key", "str"),
        ("level", "str"),
        ("path", "str"),
        ("order", "i64"),
        ("contour_key", "str"),
    ]
    assert out.keys == (None,) * out.n
    assert set(_col(out, "path")) == {"0x1.8000000000000p+0/0"}
    points = next(iter(_paths(out).values()))
    assert len(points) == 4
    assert points[0] == (0.0, 1.5)
    assert points[-1] == (1.5, 0.0)
    assert all(x + y == 1.5 for x, y in points)
    assert _col(out, "order") == tuple(range(len(points)))


def test_symmetric_field_emits_closed_ring_with_explicit_repeat() -> None:
    out = _contour(
        _grid(
            (-2.0, -1.0, 0.0, 1.0, 2.0),
            (-2.0, -1.0, 0.0, 1.0, 2.0),
            lambda x, y: x * x + y * y,
        ),
        (2.5,),
    )
    (points,) = _paths(out).values()
    assert len(points) == 13
    assert points[0] == points[-1]
    assert len(set(points[:-1])) == 12
    assert all(math.isclose(x * x + y * y, 2.5, abs_tol=0.25) for x, y in points)


@pytest.mark.parametrize(
    "values,expected",
    [
        ((3.0, 0.0, 0.0, 3.0), (((2 / 3, 0.0), (1.0, 1 / 3)),
                                      ((1 / 3, 1.0), (0.0, 2 / 3)))),
        ((1.5, 0.0, 0.0, 1.5), (((1 / 3, 0.0), (0.0, 1 / 3)),
                                      ((2 / 3, 1.0), (1.0, 2 / 3)))),
        ((0.0, 3.0, 3.0, 0.0), (((0.0, 1 / 3), (1 / 3, 0.0)),
                                      ((1.0, 2 / 3), (2 / 3, 1.0)))),
        ((0.0, 1.5, 1.5, 0.0), (((0.0, 2 / 3), (1 / 3, 1.0)),
                                      ((1.0, 1 / 3), (2 / 3, 0.0)))),
        # The average is just above the level, so all four corners have to count.
        ((2.0, 0.3, 0.3, 2.0), (((10 / 17, 0.0), (1.0, 7 / 17)),
                                      ((7 / 17, 1.0), (0.0, 10 / 17)))),
        ((0.3, 2.0, 2.0, 0.3), (((0.0, 7 / 17), (7 / 17, 0.0)),
                                      ((1.0, 10 / 17), (10 / 17, 1.0)))),
    ],
)
def test_saddle_pairing_is_pinned_by_center_average(
    values: tuple[float, float, float, float],
    expected: tuple[tuple[tuple[float, float], tuple[float, float]], ...],
) -> None:
    # Input tuple order is BL, BR, TL, TR for the row-major table.
    table = _table(
        {
            "x": (0.0, 1.0, 0.0, 1.0),
            "y": (0.0, 0.0, 1.0, 1.0),
            "z": values,
        },
        {"x": "f64", "y": "f64", "z": "f64"},
    )
    paths = tuple(_paths(_contour(table, (1.0,))).values())
    assert len(paths) == 2
    for actual_path, expected_path in zip(paths, expected, strict=True):
        for actual, wanted in zip(actual_path, expected_path, strict=True):
            assert actual == pytest.approx(wanted)


def test_grid_fields_must_be_numeric() -> None:
    dtypes = {"x": "f64", "y": "f64", "z": "str"}
    table = _table(
        {"x": (0.0, 1.0, 0.0, 1.0), "y": (0.0, 0.0, 1.0, 1.0),
         "z": (0.0, 1.0, 1.0, 2.0)},
        dtypes,
    )
    with pytest.raises(ValueError, match=r"field 'z'.*numeric"):
        _contour(table, (0.5,))


def test_non_finite_grid_value_raises_naming_the_column() -> None:
    bad = float("nan")
    table = _table(
        {"x": (0.0, 1.0, 0.0, 1.0), "y": (0.0, 0.0, 1.0, 1.0),
         "z": (0.0, bad, 1.0, 2.0)},
        {"x": "f64", "y": "f64", "z": "f64"},
    )
    with pytest.raises(ValueError, match="'z' has non-finite value nan"):
        _contour(table, (0.5,))


def test_duplicate_grid_node_raises_naming_pair() -> None:
    table = _table(
        {"x": (0.0, 1.0, 0.0, 0.0), "y": (0.0, 0.0, 1.0, 1.0),
         "z": (0.0, 1.0, 1.0, 2.0)},
        {"x": "f64", "y": "f64", "z": "f64"},
    )
    with pytest.raises(ValueError, match=r"node \(0\.0, 1\.0\).*more than once"):
        _contour(table, (0.5,))


def test_missing_grid_node_raises_naming_pair() -> None:
    full = _grid((0.0, 1.0, 2.0), (0.0, 1.0, 2.0), lambda x, y: x + y)
    table = Table(
        columns=tuple(
            Column(column.name, column.dtype, column.values[:-1])
            for column in full.columns
        ),
        keys=(None,) * 8,
        n=8,
    )
    with pytest.raises(ValueError, match=r"missing node \(2\.0, 2\.0\)"):
        _contour(table, (0.5,))


def test_non_uniform_axis_raises_naming_step() -> None:
    table = _grid((0.0, 1.0, 3.0), (0.0, 1.0), lambda x, y: x + y)
    with pytest.raises(ValueError, match=r"x field 'x'.*not uniformly spaced"):
        _contour(table, (0.5,))


def test_each_axis_requires_two_distinct_binary64_coordinates() -> None:
    table = _grid((0.0,), (0.0, 1.0), lambda x, y: x + y)
    with pytest.raises(ValueError, match="at least 2"):
        _contour(table, (0.5,))


def test_reserved_input_column_raises_before_shadowing() -> None:
    table = _table(
        {
            "x": (0.0, 1.0, 0.0, 1.0),
            "y": (0.0, 0.0, 1.0, 1.0),
            "z": (0.0, 1.0, 1.0, 2.0),
            "level": ("a", "b", "c", "d"),
        },
        {"x": "f64", "y": "f64", "z": "f64", "level": "str"},
    )
    with pytest.raises(ValueError, match="reserved"):
        _contour(table, (0.5,))


def test_crossing_z_span_overflow_raises() -> None:
    table = _table(
        {"x": (0.0, 1.0, 0.0, 1.0), "y": (0.0, 0.0, 1.0, 1.0),
         "z": (-1e308, 1e308, -1e308, 1e308)},
        {"x": "f64", "y": "f64", "z": "f64"},
    )
    with pytest.raises(ValueError, match="span.*overflows binary64"):
        _contour(table, (0.0,))


def test_i64_values_convert_before_classification_at_2_to_53() -> None:
    base = 2**53
    table = _grid(
        (0, 1),
        (0, 1),
        lambda x, y: base + ((x + y) % 2),
        dtypes=("i64", "i64", "i64"),
    )
    with pytest.raises(ValueError, match="no edge crossings"):
        _contour(table, (float(base),))
