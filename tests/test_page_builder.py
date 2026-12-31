"""Public page builder, preset expansion, immutability, and persistence."""

from __future__ import annotations

from pathlib import Path

import pytest

import finalfigure as ff


def _child(child_id: str) -> ff.FigureBuilder:
    return ff.Figure({"x": [0.5], "y": [0.5]}, id=child_id).theme("default").add(
        ff.point(fill="#123456"), x="x", y="y"
    )


# Keep conversion factors independent of the implementation's unit table.
@pytest.mark.parametrize(("unit", "factor"), [
    ("mm", 2.834645669291339),
    ("cm", 28.346456692913385),
])
def test_row_lengths_convert_through_the_declared_unit(
    unit: str, factor: float
) -> None:
    page = ff.page(size=(1000.0, 1000.0), unit="pt").row(
        [_child("only")], widths=[3.0], height=2.0, gap=1.0, unit=unit
    )
    row = page.to_json()["rows"][0]
    assert row["cells"][0]["figure"]["size"] == {
        "w": 3.0 * factor,
        "h": 2.0 * factor,
        "unit": "pt",
    }
    assert row["gap_pt"] == 1.0 * factor


# snapshot semantics


def test_row_snapshots_children_and_leaves_the_originals_untouched() -> None:
    left = _child("left").size(9.0, 9.0, "in").theme("reference")
    before = left.to_json()
    page = ff.page(size="letter", margins=0.75).theme("default").row(
        [left, _child("right").spec()],
        widths=["half-width", "half-width"],
        height=3.0,
        gap=0.5,
    )

    captured = page.spec().rows[0].cells[0].figure
    assert captured is not left.spec()
    assert left.to_json() == before
    assert captured.size == ff.PhysicalSize(234.0, 216.0, "pt")
    assert captured.theme_ref == "default"
    assert captured.fonts == []

    # Mark-level authored style survives the snapshot untouched.
    assert captured.layers[0].mark.fill == "#123456"
    assert captured.to_wire()["layers"] == before["layers"]

    assert len(left.add(ff.point(), x="x", y="y").spec().layers) == 2
    assert len(page.spec().rows[0].cells[0].figure.layers) == 1


@pytest.mark.parametrize("options,reason", [
    ({"unit": "px"}, "page unit"),
    ({"margins": -1}, "must be >= 0, got -72"),
])
def test_invalid_page_options(options: dict, reason: str) -> None:
    with pytest.raises(ff.SpecValueError, match=reason):
        ff.page(**({"size": "letter"} | options))


def test_invalid_row() -> None:
    page = ff.page(size="letter")
    child = _child("a")
    with pytest.raises(ff.SpecValueError, match="one width per figure"):
        page.row([child], widths=[1, 1], height=1)
    with pytest.raises(ff.SpecValueError, match="unknown page row widths.* preset"):
        page.row([child], widths=["unknown-width"], height=1)
    with pytest.raises(ff.SpecValueError, match="must be > 0"):
        page.row([child], widths=[0], height=1)
    with pytest.raises(ff.SpecValueError, match="duplicate child id"):
        page.row([child, child], widths=[1, 1], height=1)
    for nested in (page, ff.compose([[child]])):
        with pytest.raises(TypeError, match="cannot be a nested"):
            page.row([nested], widths=[1], height=1)  # type: ignore[list-item]


def test_save_refuses_an_incomplete_page(tmp_path: Path) -> None:
    with pytest.raises(ff.SpecValueError, match="at least one row"):
        ff.page(size="letter").save(tmp_path)
    assert not (tmp_path / "page").exists()
