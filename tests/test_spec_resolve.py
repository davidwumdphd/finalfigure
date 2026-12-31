"""Saved specifications, normalization, source data and exported keys."""

import os
from pathlib import Path

import pytest

import finalfigure as ff
from finalfigure.resolve import ResolveError
from finalfigure.spec.builder import FigureBuilder
from finalfigure.spec.data import build_layer_table, with_keys
from finalfigure.spec.properties import UNSET

from _authors import RESOLVE_ROOT, build_pr_scatter_figure


def test_resolve_without_layers_fails_cleanly() -> None:
    with pytest.raises(ResolveError) as exc_info:
        ff.Figure({"x": [1.0]}).resolve()

    assert isinstance(exc_info.value.__cause__, ValueError)
    assert str(exc_info.value.__cause__) == (
        "figure must contain at least one layer before resolve"
    )


def test_spec_json_roundtrip_byte_identical(tmp_path: Path) -> None:
    path = build_pr_scatter_figure().save(tmp_path)
    assert path == tmp_path / "precision-recall" / "spec.json"
    original = path.read_bytes()
    assert FigureBuilder.load(path).save(tmp_path).read_bytes() == original


@pytest.mark.parametrize(
    "figure_id",
    [
        "",
        "..",
        "../escaped",
        r"..\escaped",
        r"C:escaped",
        "bad\0id",
    ],
)
def test_save_rejects_unsafe_figure_id(tmp_path: Path, figure_id: str) -> None:
    figure = ff.Figure(id=figure_id)

    with pytest.raises(ValueError, match="single non-empty relative path component"):
        figure.save_spec(tmp_path / "specs")

    assert not (tmp_path / "escaped" / "spec.json").exists()


def test_save_rejects_symlinked_figure_directory(tmp_path: Path) -> None:
    root = tmp_path / "specs"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "plot").symlink_to(outside, target_is_directory=True)

    with pytest.raises(ValueError, match="must not be a symlink"):
        ff.Figure(id="plot").save_spec(root)

    assert not (outside / "spec.json").exists()


def test_save_preserves_existing_spec_when_candidate_cannot_reload(tmp_path: Path) -> None:
    figure = ff.Figure({"x": [1]}, id="plot")
    path = figure.save_spec(tmp_path)
    previous = path.read_bytes()
    with pytest.raises(ValueError, match="outside the signed 64-bit range"):
        ff.Figure({"x": [2**63]}, id="plot").add(ff.point(), x="x", y="x").save_spec(tmp_path)
    assert path.read_bytes() == previous


def test_save_preserves_existing_spec_when_atomic_replace_fails(
    tmp_path, monkeypatch
):
    figure = ff.Figure({"x": [1]}, id="plot")
    path = figure.save_spec(tmp_path)
    path.write_text("existing spec", encoding="utf-8")

    def fail_replace(source, destination):
        raise OSError("replace failed")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="replace failed"):
        figure.save_spec(tmp_path)

    assert path.read_text(encoding="utf-8") == "existing spec"
    assert list(path.parent.glob(".finalfigure-*.tmp")) == []


def test_with_keys_duplicate_is_hard_error() -> None:
    fig = build_pr_scatter_figure().spec()
    table = build_layer_table(fig.data, None, RESOLVE_ROOT)
    # Force a duplicate by keying on a low-cardinality plain column.
    with pytest.raises(ValueError, match="duplicate stable key"):
        with_keys(table, "org")


def test_changing_a_setting_in_place_changes_only_that_figure() -> None:
    first = ff.Figure()
    copy = first.theme("default")
    first.spec().style["point_radius_pt"] = 15.0
    first.spec().size.w = 2.0
    first.spec().layers.append(None)
    for untouched in (copy.spec(), ff.Figure().spec()):
        assert (untouched.style, untouched.size.w, untouched.layers) == ({}, 6.5, [])


def test_builder_immutability_no_aliasing() -> None:
    base = ff.Figure(
        ff.RefData(path="fixtures/pr_scatter.csv", sha256="x", format="csv"),
        id="f",
    )
    a = base.size(6.5, 4.5)
    b = base.size(8.0, 6.0)
    assert a.spec().size.w == 6.5
    assert b.spec().size.w == 8.0
    assert base.spec()._props.get("size", UNSET) is UNSET
