"""Statistics agree with numbers computed once by separate formulas.

Those formulas used none of the package's own statistics. Their results are the data inside
each stored reference drawing.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from _cartesian import CARTESIAN, FIGURES

from finalfigure.resolve.pipeline import _p2_build_table, _p2t_layer_tables
from finalfigure.spec.data import Table


def _reference(name: str) -> dict[str, list[dict]]:
    drawing = json.loads((CARTESIAN / name / "review" / f"{name}.vega.json").read_text(encoding="utf-8"))
    return {entry["name"]: entry["values"] for entry in drawing["data"]}


def _tables(name: str) -> tuple[Table | None, ...]:
    fig = FIGURES[name]().spec()
    return _p2t_layer_tables(fig, _p2_build_table(fig, Path(".")))


def _assert_same(table: Table | None, rows: list[dict], *columns: str) -> None:
    assert table is not None
    for name in columns:
        assert table.column(name).values == pytest.approx([row[name] for row in rows], abs=1e-12)


def test_smooth_tables_match_independent_rolling_and_loess_references() -> None:
    _raw, rolling, loess = _tables("smooth-lines")
    reference = _reference("smooth-lines")
    _assert_same(rolling, reference["rolling"], "x", "smooth")
    _assert_same(loess, reference["loess"], "x", "smooth")


def test_boxplot_tables_match_independent_tukey_geometry() -> None:
    boxes, *_whiskers, outliers = _tables("boxplot-basic")
    reference = _reference("boxplot-basic")
    assert boxes.column("level").values == tuple(row["level"] for row in reference["boxes"])
    _assert_same(boxes, reference["boxes"], "center", "x_lo", "x_hi", "q1", "median", "q3", "lo", "hi")
    _assert_same(outliers, reference["outliers"], "center", "value")


def test_violin_tables_match_independent_normalized_density_paths() -> None:
    for table, row in zip(_tables("violin-basic"), _reference("violin-basic")["violins"], strict=True):
        value, low, high = (table.column(name).values for name in ("value", "pos_lo", "pos_hi"))
        # The reference stores each outline in panel points: up one side and back down the other.
        outline = [*zip(low, value), *reversed([*zip(high, value)])]
        points = [tuple(map(float, pair.split(","))) for pair in row["path"].strip("MZ").split("L")]
        for (position, level), point in zip(outline, points, strict=True):
            assert (360 * (position + 0.5) / 3, 220 * (1 - level / 9)) == pytest.approx(point, abs=1e-9)
