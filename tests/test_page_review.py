"""Page-aware annotation review routing and persistence."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import finalfigure as ff
from _server_cases import _post, _serving, _state, label_edit, reset_label, save_label
from finalfigure.annotation_overrides import (
    load_all_annotation_positions,
    write_annotation_position,
)
from finalfigure.figureserver import RequestError
from finalfigure.reviewserver import ReviewSession

ANNOTATION_ID = "model-labels"
ITEM_KEY = "model-d"


_IDENTITY = {"annotation_id": ANNOTATION_ID, "item_key": ITEM_KEY}
_LEFT = {"child_id": "left", **_IDENTITY}
_OFFSET = {"dx_pt": 5.0, "dy_pt": -4.0}


def _labelled_child(child_id: str, overrides: str | None) -> ff.FigureBuilder:
    plot = (
        ff.Figure({"model": [ITEM_KEY], "org": ["Acme"], "x": [0.5], "y": [0.5]}, id=child_id)
        .add(ff.point(r=3), key="model", x="x", y="y", color="org")
        .scale(
            x=ff.linear(domain=[0, 1], ticks=[0, 1]),
            y=ff.linear(domain=[0, 1], ticks=[0, 1]),
            color=ff.categorical("org"),
        )
        .guide(legend="none")
        .annotate(ff.direct_labels(text="model", id=ANNOTATION_ID))
    )
    return plot if overrides is None else plot.annotation_overrides(overrides)


def _page(*children: ff.FigureBuilder) -> ff.PageBuilder:
    if not children:
        children = (_labelled_child("left", "left.json"), _labelled_child("right", "right.json"))
    return ff.page(size="letter", margins=0.75, labels="A", id="review-page").row(
        list(children), widths=["half-width"] * len(children), height=3, gap=0.5,
    )


def _item(state: dict, child_id: str) -> dict:
    matches = [
        item
        for item in state["items"]
        if item["child_id"] == child_id and item["item_key"] == ITEM_KEY
    ]
    assert len(matches) == 1, matches
    return matches[0]


def test_page_http_save_and_reset_preserve_the_full_routing_identity(tmp_path: Path) -> None:
    session = ReviewSession(_page().save_spec(tmp_path))
    left = session.root / "left.json"
    right = session.root / "right.json"
    with _serving(session) as base:
        status, body, _ = _post(f"{base}/save", label_edit(_state(base), **_LEFT, **_OFFSET))
        assert status == 200, body
        state = json.loads(body)["state"]
        assert _item(state, "left")["offset"] == _OFFSET
        assert _item(state, "right")["saved"] is False
        assert load_all_annotation_positions(left)[ANNOTATION_ID][ITEM_KEY].dx_pt == 5.0
        assert not right.exists()
        restarted = ReviewSession(session.spec_path).payload()["state"]
        assert _item(restarted, "left")["offset"] == _OFFSET

        status, body, _ = _post(f"{base}/save", label_edit(_state(base), **_IDENTITY, **_OFFSET))
        assert status == 400
        assert "unknown page child None" in body

        status, body, _ = _post(f"{base}/reset", label_edit(_state(base), **_LEFT))
        assert status == 200, body

    assert load_all_annotation_positions(left) == {}
    assert not right.exists()


def test_page_review_rejects_sidecars_that_alias_each_other_or_the_spec(tmp_path: Path) -> None:
    page = _page()
    spec_path = page.save_spec(tmp_path / "aliases")
    shared = spec_path.parent / "shared.json"
    (spec_path.parent / "left.json").symlink_to(shared)
    (spec_path.parent / "right.json").symlink_to(shared)

    with pytest.raises(ValueError, match="alias the same file"):
        ReviewSession(spec_path)

    hardlink_path = page.save_spec(tmp_path / "hardlinks")
    left = hardlink_path.parent / "left.json"
    right = hardlink_path.parent / "right.json"
    left.write_text("{}", encoding="utf-8")
    right.hardlink_to(left)
    with pytest.raises(ValueError, match="alias the same file"):
        ReviewSession(hardlink_path)

    spec_alias_page = _page(_labelled_child("only", "spec.json"))
    spec_alias_path = spec_alias_page.save_spec(tmp_path / "spec-alias")
    with pytest.raises(ValueError, match="must not alias the reviewed spec"):
        ReviewSession(spec_alias_path)


def test_page_rejected_save_preserves_the_targeted_sidecar(tmp_path: Path) -> None:
    session = ReviewSession(_page().save_spec(tmp_path))
    save_label(session, **_LEFT, **_OFFSET)
    sidecar = session.root / "left.json"
    before = sidecar.read_bytes()
    with pytest.raises(RequestError, match="not saved"):
        save_label(session, **_LEFT, dx_pt=400, dy_pt=0)
    assert sidecar.read_bytes() == before
    assert _item(session.payload()["state"], "left")["offset"] == _OFFSET


def test_page_starts_in_recovery_mode_for_an_unrenderable_child_pin(tmp_path: Path) -> None:
    spec_path = _page().save_spec(tmp_path)
    write_annotation_position(spec_path.parent / "left.json", **_IDENTITY, dx_pt=400, dy_pt=0)
    session = ReviewSession(spec_path)
    recovery = session.payload()["state"]
    assert recovery["resolve_error"]
    assert recovery["adjustments"][0]["child_id"] == "left"
    payload = reset_label(session, **_LEFT)
    assert "resolve_error" not in payload["state"]
    assert _item(payload["state"], "left")["saved"] is False


def test_page_stale_adjustment_stays_child_scoped_and_removable(tmp_path: Path) -> None:
    session = ReviewSession(_page().save_spec(tmp_path))
    stale = {**_IDENTITY, "item_key": "removed-model"}
    write_annotation_position(session.root / "left.json", **stale, **_OFFSET)
    assert session.payload()["state"]["adjustments"] == [
        {"child_id": "left", **stale, "offset": _OFFSET, "resolved": False}
    ]
    payload = reset_label(session, child_id="left", **stale)
    assert payload["state"]["adjustments"] == []


def test_a_loaded_figure_finds_its_label_positions_beside_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.chdir(tmp_path / "elsewhere")
    child = _labelled_child("left", "left.json")
    for plot, kind in ((child, ff.FigureBuilder), (_page(child), ff.PageBuilder)):
        path = plot.save_spec(tmp_path / kind.__name__)
        before = kind.load(path).to_svg()
        write_annotation_position(path.parent / "left.json", **_IDENTITY, **_OFFSET)
        loaded = kind.load(path)
        assert loaded.to_svg() != before
        assert loaded.to_svg() == loaded.to_svg(root=path.parent) == loaded.to_svg(root=tmp_path / "elsewhere")


def test_a_loaded_figure_keeps_its_label_positions_on_a_new_page(tmp_path: Path) -> None:
    loaded = []
    for name in ("left", "right"):
        path = _labelled_child(name, f"{name}.json").save_spec(tmp_path / name)
        write_annotation_position(path.parent / f"{name}.json", **_IDENTITY, **_OFFSET)
        loaded.append(ff.FigureBuilder.load(path))
    left, right = loaded
    folder = tmp_path / "left" / "left"
    for made in (_page(left), ff.compose([[left]])):
        moved = made.to_svg()
        assert moved == made.to_svg(root=folder) == made.to_svg(root=tmp_path)
        (folder / "left.json").rename(tmp_path / "aside.json")
        assert made.to_svg() != moved
        (tmp_path / "aside.json").rename(folder / "left.json")
        with pytest.raises(ValueError, match="copy that file to"):
            made.save_spec(tmp_path / "new")
    (tmp_path / "old" / "left").mkdir(parents=True)
    write_annotation_position(tmp_path / "old" / "left" / "left.json", **_IDENTITY, dx_pt=1.0, dy_pt=2.0)
    with pytest.raises(ValueError, match="which is different"):
        left.save_spec(tmp_path / "old")
    for both in (_page(left, right), ff.compose([[left, right]])):
        assert both.to_svg() == both.to_svg(root=tmp_path) != type(both)(both.spec()).to_svg()
        with pytest.raises(ValueError, match="copy that file to"):
            both.save_spec(tmp_path / "new")
    (tmp_path / "left" / "left" / "left.json").rename(tmp_path / "moved.json")
    with pytest.raises(ValueError, match="which this figure does not have"):
        ff.FigureBuilder.load(tmp_path / "left" / "left" / "spec.json").save_spec(tmp_path / "old")
