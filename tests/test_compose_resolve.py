"""Resolved-document grid composition and reference namespacing."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from _marks_cases import _declared_child, _items
import finalfigure as ff
from finalfigure import geom
from finalfigure.fonts import inter_static
from finalfigure.resolve import ResolveError, resolve
from finalfigure.resolve.compose import _resolve_compose
from finalfigure.spec import nodes
from finalfigure.text import font_metrics


def _compose(*, labels: str | None = None, gutter: float | None = 5.0) -> nodes.Compose:
    return nodes.Compose(
        id="grid",
        gutter_pt=gutter,
        labels=labels,
        label_size_pt=10.0 if labels is not None else None,
        label_weight=600,
        rows=[
            [_declared_child("a", 100.0, 80.0), _declared_child("b", 120.0, 70.0)],
            [_declared_child("c", 90.0, 60.0)],
        ],
    )


def test_label_bands_use_real_metrics_and_paint_after_figures() -> None:
    comp = _compose(labels="a")
    doc = resolve(comp, root=Path("."))
    metrics = font_metrics(inter_static(600))
    band = (
        (metrics.typo_ascender - metrics.typo_descender)
        * comp.label_size_pt
        / metrics.upem
    )
    assert doc.height_pt == 80.0 + 60.0 + 5.0 + 2.0 * band
    assert [item.role for _pos, item in doc.root.items] == [
        "figure",
        "figure",
        "figure",
        "annotation",
        "annotation",
        "annotation",
    ]
    labels = [
        next(item for item in _items(group, geom.GlyphRun))
        for _pos, group in doc.root.items[3:]
    ]
    assert [(run.text, run.font_id, run.weight) for run in labels] == [
        ("a", "label", 600),
        ("b", "label", 600),
        ("c", "label", 600),
    ]


def test_child_resolve_errors_gain_cell_provenance_and_keep_the_inner_stage(
    tmp_path: Path,
) -> None:
    missing = ff.Figure(
        ff.RefData(
            path="missing.csv",
            sha256="0" * 64,
            format="csv",
            dtypes={"x": "f64", "y": "f64"},
        ),
        id="missing",
    ).add(
        ff.point(),
        x="x",
        y="y",
    )
    comp = nodes.Compose(rows=[[missing.spec()]])
    with pytest.raises(ResolveError) as exc_info:
        resolve(comp, root=tmp_path)
    assert str(exc_info.value).startswith(
        "while resolving composed child [0,0] in figure 'missing': "
    )
    assert isinstance(exc_info.value.__cause__, ResolveError)
    assert "building tables" in str(exc_info.value.__cause__)


def test_a_composed_page_too_large_for_pdf_is_rejected() -> None:
    comp = nodes.Compose(gutter_pt=0.0, rows=[[_declared_child("a", 14401.0, 200.0)]])
    with pytest.raises(ValueError, match="exceeds the 14400pt PDF page limit"):
        _resolve_compose(comp, Path("."), None)


def test_label_wider_than_its_column_fails_loudly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = importlib.import_module("finalfigure.resolve")
    fake = geom.Document(0.1, 20.0, geom.Group(role="root", id="root"))
    monkeypatch.setattr(module, "resolve", lambda *_args, **_kwargs: fake)
    with pytest.raises(ValueError, match=r"label 'a' at cell \[0,0\].*exceeding"):
        _resolve_compose(
            nodes.Compose(
                gutter_pt=0.0,
                labels="a",
                rows=[[_declared_child("fake", 10.0, 10.0)]],
            ),
            Path("."),
            None,
        )
