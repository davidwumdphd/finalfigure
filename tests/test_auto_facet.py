"""Automatic shared-scale facets from semantic public declarations."""

from __future__ import annotations


import pytest

import finalfigure as ff
from finalfigure.geom import (
    Group,
    Rect,
)
from finalfigure.resolve import ResolveError
from finalfigure.spec import nodes


DATA = {
    "id": ["a", "b", "c", "d", "e", "f"],
    "x": [1.0, 2.0, 3.0, 2.0, 4.0, 5.0],
    "y": [2.0, 3.0, 4.0, 5.0, 6.0, 7.0],
    "panel": ["B", "A", "B", "C", "A", "C"],
    "group": ["g1", "g2", "g1", "g2", "g1", "g2"],
}

LINE_DATA = {
    "id": [
        f"{panel}/{series}/{x}"
        for panel in ("B", "A", "C")
        for series in ("u", "v")
        for x in range(3)
    ],
    "x": [
        float(x)
        for _panel in ("B", "A", "C")
        for _series in ("u", "v")
        for x in range(3)
    ],
    "y": [
        float(x + panel_index + (0.4 if series == "v" else 0.0))
        for panel_index, _panel in enumerate(("B", "A", "C"))
        for series in ("u", "v")
        for x in range(3)
    ],
    "panel": [
        panel
        for panel in ("B", "A", "C")
        for _series in ("u", "v")
        for _x in range(3)
    ],
    "series": [
        series
        for _panel in ("B", "A", "C")
        for series in ("u", "v")
        for _x in range(3)
    ],
}

_FACET_ORDER = ("A", "B", "C")
_FACET_COL_GAP_PT = 12.0
_FACET_ROW_GAP_PT = 19.0
_LINE_PANEL_A = Rect(42.80029296875, 42.0, 180.7744140625, 110.5)


def _plot(
    data: dict[str, list[object]] | None = None,
    *,
    cols: int = 2,
    order: list[str] | None = None,
) -> ff.FigureBuilder:
    return (
        ff.Figure(DATA if data is None else data, id="auto-facet").theme("default")
        .add(ff.point(), key="id", x="x", y="y", color="group")
        .facet("panel", cols=cols, order=order)
    )


def _line_plot(data: dict[str, list[object]] | None = None) -> ff.FigureBuilder:
    values = LINE_DATA if data is None else data
    facet_count = len(set(values["panel"]))
    return (
        ff.Figure(values, id="auto-line-facet").theme("default")
        .add(
            ff.line(width=2.0, dash=(4.0, 2.0)),
            key="id",
            x="x", y="y", color="series",
        )
        .facet("panel", cols=min(2, facet_count))
    )


def _line_points_by_panel_series(root: Group) -> dict[str, tuple[float, ...]]:
    marks = next(group for _, group in root.items if group.id == "data-marks")
    return {
        f"{panel.id.split('/')[0]}/{series.id}": series.items[0][1].points
        for _, panel in marks.items for _, series in panel.items
    }


def _expected_facet_position(
    panel: str,
    x: float,
    y: float,
    *,
    panel_a: Rect,
    x_domain: tuple[float, float],
    y_domain: tuple[float, float],
) -> tuple[float, float]:
    panel_index = _FACET_ORDER.index(panel)
    panel_x = panel_a.x + (panel_index % 2) * (
        panel_a.w + _FACET_COL_GAP_PT
    )
    panel_y = panel_a.y + (panel_index // 2) * (
        panel_a.h + _FACET_ROW_GAP_PT
    )
    x_low, x_high = x_domain
    y_low, y_high = y_domain
    return (
        panel_x + (x - x_low) / (x_high - x_low) * panel_a.w,
        panel_y + (y_high - y) / (y_high - y_low) * panel_a.h,
    )


def _cause(plot: ff.FigureBuilder) -> ValueError:
    with pytest.raises(ResolveError) as exc_info:
        plot.resolve()
    assert isinstance(exc_info.value.__cause__, ValueError)
    return exc_info.value.__cause__


def test_facet_row_order_and_json_round_trip() -> None:
    canonical = _line_plot()
    reversed_rows = _line_plot({name: list(reversed(values)) for name, values in LINE_DATA.items()})
    loaded = nodes.from_json(canonical.to_json())
    expected = canonical.resolve().to_json()
    assert nodes.to_json(loaded) == canonical.to_json()
    assert reversed_rows.resolve().to_json() == expected
    assert ff.resolve(loaded).to_json() == expected
    assert canonical.to_svg() == reversed_rows.to_svg()


def test_facet_reopens_with_a_row_label_shifted_in_from_below_the_scale() -> None:
    data = {"id": ["a", "b"], "panel": ["One", "Two"], "x": [0.25, 0.55],
            "y": [0.25, 0.8], "anchor": [-0.01, 0.8], "note": ["Here", "There"]}
    plot = (ff.Figure(data).add(ff.point(), key="id", x="x", y="y")
            .add(ff.text(align="left", dy=-8), text="note", y="anchor")
            .scale(x=ff.linear(domain=[0, 1]), y=ff.linear(domain=[0, 1]))
            .facet("panel", cols=2).size(500, 265, unit="pt"))
    saved = nodes.from_json(plot.to_json())
    assert "Here" in ff.to_svg(saved)
    ff.check(ff.resolve(saved), overlaps=True, trimmed=True)


def test_facet_points_and_text_share_numeric_domains() -> None:
    def labeled(data: dict[str, list[object]]) -> ff.FigureBuilder:
        return _plot(data).add(ff.text(), text="id", y="y", x=ff.val(8.))

    plot = labeled(DATA)
    numeric_strings = labeled(dict(DATA, x=list(map(str, DATA["x"]))))
    assert numeric_strings.resolve().to_json() == plot.resolve().to_json()
    assert "extends outside the physical page" in str(_cause(plot.scale(x=ff.linear(domain=(0., 6.)))))
    assert "outside the declared y range" in str(_cause(plot.scale(y=ff.linear(domain=(3., 7.)))))


def test_facet_requires_an_explicit_key() -> None:
    plot = (
        ff.Figure(DATA)
        .add(ff.point(), x="x", y="y")
        .facet("panel")
    )
    assert "names each row" in str(_cause(plot))


def test_facet_rejects_unsupported_marks() -> None:
    extra = _plot().add(ff.rule(), y=ff.val(0.0))

    assert "Point, Line, Segment" in str(_cause(extra))


def test_facet_legend_swatch_has_the_point_shape() -> None:
    diamond = "M0,-1L1,0L0,1L-1,0Z"
    doc = ff.Figure(DATA).add(
        ff.point(shape=diamond), x="x", y="y", key="id", color="group",
    ).facet("panel").resolve()
    legend = next(g for _, g in doc.root.items if g.id == "legend")
    swatch = legend.items[0][1]
    assert swatch.verbs == ("M", "L", "L", "L", "Z")


def test_facet_field_must_be_distinct_from_key() -> None:
    plot = ff.Figure(DATA).add(ff.point(), x="x", y="y", color="group", key="id").facet("id")
    assert "must be distinct" in str(_cause(plot))


@pytest.mark.parametrize(
    ("order", "message"), [(["A", "B"], "exactly cover"), (["A", "A", "C"], "unique")]
)
def test_facet_order_must_exactly_cover_unique_observed_values(
    order: list[str],
    message: str,
) -> None:
    assert message in str(_cause(_plot(order=order)))


def test_facet_column_count_is_bounded() -> None:
    for cols in (0, 1.7):
        with pytest.raises(ValueError, match="cols"):
            _plot(cols=cols)


def test_facet_rejects_nonprintable_values() -> None:
    data = {name: list(values) for name, values in DATA.items()}
    data["panel"][0] = "bad\nlabel"
    assert "control character" in str(_cause(_plot(data)))


def test_facet_rejects_unsupported_guides() -> None:
    grid = _plot().guide(grid="x")
    rotated = _plot().guide(axis="x", label_angle=30.0)
    values = _plot().guide(legend="color", values=["g1"])

    assert "grid guides" in str(_cause(grid))
    assert "rotated axis labels" in str(_cause(rotated))
    assert "custom legend" in str(_cause(values))


def test_facet_rejects_panels_that_are_too_small_or_have_long_headers() -> None:
    small = _plot().size(150.0, 100.0, "pt")
    data = {name: list(values) for name, values in DATA.items()}
    data["panel"] = ["A" * 100 if value == "A" else value for value in data["panel"]]
    small_error = str(_cause(small))

    assert (
        "too small" in small_error
        or "leaves" in small_error
        or "legend height" in small_error
    )
    assert "header" in str(_cause(_plot(data)))


def test_line_facet_mark_positions_match_independent_affine_mapping() -> None:
    plot = _line_plot().scale(x=ff.linear(domain=[-0.5, 2.5]), y=ff.linear(domain=[-1, 5]))
    actual = _line_points_by_panel_series(plot.resolve().root)
    rows = list(
        zip(
            LINE_DATA["x"],
            LINE_DATA["y"],
            LINE_DATA["panel"],
            LINE_DATA["series"],
            strict=True,
        )
    )
    expected: dict[str, tuple[float, ...]] = {}
    for panel in _FACET_ORDER:
        for series in ("u", "v"):
            series_rows = sorted(
                (
                    (float(x), float(y))
                    for x, y, row_panel, row_series in rows
                    if row_panel == panel and row_series == series
                ),
                key=lambda row: row[0],
            )
            expected[f"{panel}/{series}"] = tuple(
                coordinate
                for x, y in series_rows
                for coordinate in _expected_facet_position(
                    panel,
                    x,
                    y,
                    panel_a=_LINE_PANEL_A,
                    x_domain=(-0.5, 2.5),
                    y_domain=(-1.0, 5.0),
                )
            )

    assert actual.keys() == expected.keys()
    for key, points in expected.items():
        assert actual[key] == pytest.approx(points, abs=1e-9)


def _interior_escape_plot() -> ff.FigureBuilder:
    rows = [
        ("P00/0", 1.0, 0.0, "P00"),
        ("P00/1", 27.0, 1.0, "P00"),
        ("P01/0", 16.0, -9.0, "P01"),
        ("P01/1", 14.0, 3.0, "P01"),
        ("P01/2", 24.0, 7.0, "P01"),
        ("P01/3", 2.0, 0.0, "P01"),
        ("P02/0", 0.0, 0.0, "P02"),
        ("P02/1", 35.0, 1.0, "P02"),
    ]
    data = {
        name: [row[index] for row in rows]
        for index, name in enumerate(("id", "x", "y", "panel"))
    }
    return (
        ff.Figure(data).theme("default")
        .size(587.0, 700.0, "pt")
        .add(
            ff.line(width=1.0, series_width={"series": 30.0}),
            x="x",
            y="y",
            key="id",
        )
        .facet("panel", cols=1)
    )


def test_a_thick_line_stays_inside_an_interior_facet_panel() -> None:
    _interior_escape_plot().resolve()


def test_a_sharp_peak_fits_its_panel() -> None:
    for peak in range(12, 31, 2):
        data = {"id": list("abcdef"), "week": [0, 1, 2] * 2, "score": [10, 9, 11, 2, peak, 4], "arm": ["C"] * 3 + ["D"] * 3}
        plot = ff.Figure(data).size(3, 2.5).add(ff.line(), key="id", x="week", y="score").facet("arm")
        plot.resolve()  # refuses a line whose corner is cut off
