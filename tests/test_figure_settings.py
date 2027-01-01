"""Saved global styling changes resolve to geometry and preserve manual edits."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from _marks_cases import _walk
from _server_cases import _post, _serving, label_edit
import finalfigure as ff
from finalfigure import geom
from finalfigure.annotation_overrides import write_annotation_position
from _compare import mark_centroids
from finalfigure.figureserver import RequestError
from finalfigure.reviewserver import ReviewSession
from finalfigure.spec import builder, nodes


def _plot() -> ff.Figure:
    return (
        ff.Figure({
            "id": ["a", "b"], "name": ["Alpha", "Beta"],
            "x": [0.25, 0.65], "y": [0.3, 0.6],
        }, id="settings-example")
        .size(420, 320, unit="pt")
        .add(ff.line(width=1.25), key="id", x="x", y="y")
        .add(ff.point(r=2.5), key="id", x="x", y="y")
        .add(ff.text(content="Group note", size=8, id="group-note"),
             x=ff.val(0.5), y=ff.val(0.9))
        .scale(
            x=ff.linear(domain=[0, 1], ticks=[0, 0.5, 1], tick_labels=["0%", "50%", "100%"]),
            y=ff.linear(domain=[0, 1], ticks=[0, 0.5, 1], tick_labels=["0", "0.5", "1"]),
        )
        .frame(left=65, right=45, top=35, bottom=60)
        .guide(axis="x", title="Horizontal")
        .guide(axis="y", title="Vertical")
        .annotate(ff.direct_labels(id="names", text="name", from_layer=1))
        .annotation_overrides("annotations.json")
    )


def _runs(doc: geom.Document) -> dict[str, geom.GlyphRun]:
    return {item.text: item for _, item in _walk(doc.root) if isinstance(item, geom.GlyphRun)}


def _session(root: Path) -> ReviewSession:
    path = _plot().save_spec(root)
    write_annotation_position(path.parent / "annotations.json", annotation_id="names",
                              item_key="a", dx_pt=30, dy_pt=-20)
    return ReviewSession(path, root=root)


def _apply(session: ReviewSession, **changes: object) -> dict:
    return session.settings(revision=session.payload()["state"]["revision"], changes=changes)


def test_hiding_ticks_and_reopening_preserves_their_size(tmp_path: Path) -> None:
    path = _plot().guide(axis="x", tick_length=6, tick_width=1.2).save_spec(tmp_path)
    session = ReviewSession(path, root=tmp_path)
    original = ff.to_svg(session.figure, root=tmp_path)
    _apply(session, x_show_ticks=False)
    reopened = ReviewSession(path, root=tmp_path)
    assert not reopened.payload()["state"]["settings"]["values"]["x_show_ticks"]
    assert ff.to_svg(reopened.figure, root=tmp_path) != original
    _apply(reopened, x_show_ticks=True)
    assert ff.to_svg(reopened.figure, root=tmp_path) == original


def test_style_sizes_are_independent_and_marks_keep_data_coordinates(tmp_path: Path) -> None:
    original = _plot()
    styled = original.style(label_size_pt=12, tick_label_size_pt=7, title_size_pt=10,
                            point_radius_pt=5, line_width_pt=3, axis_width_pt=2,
                            gridline_width_pt=0.75, leader_width_pt=1.5)
    before = ff.resolve(original, root=tmp_path)
    doc = ff.resolve(styled, root=tmp_path)
    runs = _runs(doc)
    assert runs["Alpha"].size == runs["Beta"].size == runs["Group note"].size == 12
    assert runs["50%"].size == runs["0.5"].size == 7
    assert runs["Horizontal"].size == runs["Vertical"].size == 10
    assert mark_centroids(doc) == mark_centroids(before)
    assert (doc.width_pt, doc.height_pt) == (420, 320)
    assert original.spec().layers[0].mark.width == 1.25
    assert original.spec().layers[1].mark.r == 2.5
    assert original.spec().layers[2].mark.size == 8
    for symbol in doc.symbols:
        xs, ys = symbol.path.points[::2], symbol.path.points[1::2]
        assert max(xs) - min(xs) == pytest.approx(10)
        assert max(ys) - min(ys) == pytest.approx(10)
    mark_paths = [item for group, item in _walk(doc.root)
                  if group.role == "mark" and isinstance(item, geom.Path)]
    assert mark_paths and all(path.stroke.width == 3 for path in mark_paths)
    axis_paths = [item for group, item in _walk(doc.root)
                  if group.id.startswith("axis-") and isinstance(item, geom.Path)]
    assert axis_paths and all(path.stroke.width == 2 for path in axis_paths)
    grid_paths = [item for group, item in _walk(doc.root)
                  if group.id.startswith("grid") and isinstance(item, geom.Path)]
    assert grid_paths and all(path.stroke.width == 0.75 for path in grid_paths)
    label_paths = [item for group, item in _walk(doc.root)
                   if group.id == "labels" and isinstance(item, geom.Path)]
    assert label_paths and all(path.stroke.width == 1.5 for path in label_paths)
    reloaded = nodes.from_json(styled.to_json())
    assert ff.to_svg(styled, root=tmp_path) == ff.to_svg(reloaded, root=tmp_path)
    assert ff.to_pdf(styled, root=tmp_path) == ff.to_pdf(reloaded, root=tmp_path)


def test_settings_show_what_is_drawn(tmp_path: Path) -> None:
    session = _session(tmp_path)
    values = session.payload()["state"]["settings"]["values"]
    shown = {"width_in": 420 / 72, "point_radius_pt": 2.5, "line_width_pt": 1.25, "x_title": "Horizontal",
             "x_min": 0, "x_max": 1, "x_ticks": [0, 0.5, 1], "x_tick_format": "percent", "y_tick_format": "number",
             "x_show_ticks": True, "x_show_grid": True,
             # The note is 8 pt and the labels are not, so there is no one size to show.
             "label_size_pt": None}
    assert {name: values[name] for name in shown} == shown
    hidden = _apply(session, x_show_grid=False, y_show_ticks=False, point_radius_pt=4)
    values = hidden["state"]["settings"]["values"]
    assert (values["x_show_grid"], values["y_show_grid"], values["x_show_ticks"], values["y_show_ticks"],
            values["point_radius_pt"]) == (False, True, True, False, 4)

    for change, size in (({"width_in": 6}, (432, 320)), ({"height_in": 5}, (432, 360))):
        _apply(session, **change)
        assert (session.figure.size.width_pt(), session.figure.size.height_pt()) == pytest.approx(size)


def test_settings_persist_export_and_restart_without_changing_pins(tmp_path: Path) -> None:
    session = _session(tmp_path)
    before = session.payload()["state"]
    pin_bytes = (session.home / "annotations.json").read_bytes()
    payload = _apply(session, label_size_pt=11, tick_label_size_pt=8,
                     title_size_pt=12, line_width_pt=2, point_radius_pt=4)
    assert payload["state"]["revision"] != before["revision"]
    assert (session.home / "annotations.json").read_bytes() == pin_bytes
    old_item = next(item for item in before["items"] if item["item_key"] == "a")
    new_item = next(item for item in payload["state"]["items"] if item["item_key"] == "a")
    assert new_item["offset"] == old_item["offset"]
    assert new_item["anchor"] == old_item["anchor"]
    assert new_item["saved"] is True
    reopened = ReviewSession(session.spec_path, root=tmp_path)
    assert reopened.payload()["svg"] == payload["svg"]
    assert reopened.payload()["state"]["settings"] == payload["state"]["settings"]
    saved = ff.Figure.load(session.spec_path)
    assert ff.to_svg(saved, root=tmp_path).encode() == session.export("svg")
    assert ff.to_pdf(saved, root=tmp_path) == session.export("pdf")


def test_axes_change_domains_titles_ticks_and_preserve_percent_format(tmp_path: Path) -> None:
    session = _session(tmp_path)
    assert session.payload()["state"]["settings"]["values"]["x_tick_format"] == "percent"
    _apply(session, x_min=0, x_max=2, x_ticks=[0, 0.25, 1, 2], x_title="Revised X",
           y_title="Revised Y", x_show_grid=False, y_show_grid=False, y_show_ticks=False)
    doc = ff.resolve(session.figure, root=tmp_path)
    texts = _runs(doc)
    assert {"0%", "25%", "100%", "200%", "Revised X", "Revised Y"} <= texts.keys()
    assert "50%" not in texts and "Horizontal" not in texts and "Vertical" not in texts
    assert mark_centroids(doc)["a"] == pytest.approx((65 + 310 * 0.25 / 2, 35 + 225 * 0.7))
    paths_y = [item for group, item in _walk(doc.root)
               if group.id.startswith("axis-y/") and isinstance(item, geom.Path)]
    assert len(paths_y) == 1  # spine only; tick labels remain visible
    assert not any(group.id.startswith("grid") and isinstance(item, geom.Path)
                   for group, item in _walk(doc.root))
    ticks = [1.0000001, 1.0000005, 1.0000009]
    for fmt, expected in (("number", list(map(str, ticks))),
                          ("percent", ["100.00001%", "100.00005%", "100.00009%"])):
        _apply(session, x_ticks=ticks, x_tick_format=fmt)
        assert session.figure.scales["x"].tick_labels == expected
        assert session.payload()["state"]["settings"]["values"]["x_tick_format"] == fmt


@pytest.mark.parametrize("changes", [
    {"label_size_pt": True},
    {"x_min": 2},
    {"x_ticks": [0, 0.5, 0.5]},
    {"font": "../outside.ttf"},
])
def test_invalid_settings_leave_all_saved_and_session_state_unchanged(
    tmp_path: Path, changes: dict,
) -> None:
    session = _session(tmp_path)
    spec_bytes = session.spec_path.read_bytes()
    pin_bytes = (session.home / "annotations.json").read_bytes()
    svg, state = session.payload()["svg"], session.payload()["state"]
    with pytest.raises(RequestError) as rejected:
        _apply(session, **changes)
    assert rejected.value.status == 400
    assert session.spec_path.read_bytes() == spec_bytes
    assert (session.home / "annotations.json").read_bytes() == pin_bytes
    assert session.payload()["svg"] == svg
    assert session.payload()["state"] == state


def test_unrenderable_settings_candidate_does_not_publish(tmp_path: Path) -> None:
    session = _session(tmp_path)
    _apply(session, label_size_pt=10)
    before = (session.spec_path.read_bytes(), (session.home / "annotations.json").read_bytes(),
              session.payload()["svg"], session.payload()["state"])
    with pytest.raises(RequestError, match="render|page"):
        _apply(session, x_title="Wide title " * 25)
    after = (session.spec_path.read_bytes(), (session.home / "annotations.json").read_bytes(),
             session.payload()["svg"], session.payload()["state"])
    assert after == before


def test_stale_browser_and_independent_session_cannot_overwrite_settings(tmp_path: Path) -> None:
    first = _session(tmp_path)
    other = ReviewSession(first.spec_path, root=tmp_path)
    outdated = other.payload()["state"]
    accepted = _apply(first, line_width_pt=2)
    bytes_after = first.spec_path.read_bytes()
    for session in (first, other):
        with pytest.raises(RequestError) as rejected:
            session.settings(revision=outdated["revision"], changes={"line_width_pt": 3})
        assert rejected.value.status == 409
    assert first.spec_path.read_bytes() == bytes_after
    assert ReviewSession(first.spec_path, root=tmp_path).payload()["svg"] == accepted["svg"]
    with pytest.raises(RequestError) as rejected:
        other.save(**label_edit(outdated, annotation_id="names", item_key="a", dx_pt=20, dy_pt=-20))
    assert rejected.value.status == 409


def test_settings_follow_spec_symlink_and_preserve_its_shared_target(tmp_path: Path) -> None:
    original = _session(tmp_path)
    alias = tmp_path / "linked-spec.json"
    alias.symlink_to(original.spec_path)
    linked = ReviewSession(alias, root=tmp_path)
    revision = original.payload()["state"]["revision"]
    linked.settings(revision=revision, changes={"line_width_pt": 2})
    assert alias.is_symlink()
    assert json.loads(original.spec_path.read_text())["style"]["line_width_pt"] == 2
    with pytest.raises(RequestError) as rejected:
        original.settings(revision=revision, changes={"line_width_pt": 3})
    assert rejected.value.status == 409
    assert original.payload()["state"]["settings"]["values"]["line_width_pt"] == 2


def test_font_selection_uses_real_root_owned_face_and_reproduces_exports(tmp_path: Path) -> None:
    from _fontfactory import build_test_font

    font_dir = tmp_path / "fonts"
    font_dir.mkdir()
    (font_dir / "proof.ttf").write_bytes(build_test_font(family="Proof Sans", width=500))
    session = _session(tmp_path)
    choices = session.payload()["state"]["settings"]["font_options"]
    assert any(choice["value"] == "fonts/proof.ttf" for choice in choices)
    payload = _apply(session, font="fonts/proof.ttf")
    doc = ff.resolve(session.figure, root=tmp_path)
    assert doc.faces and {face.family for face in doc.faces} == {"Proof Sans"}
    # The generated face gives every ASCII glyph a 500/1000 em advance.
    # This verifies real shaping uses that face rather than a family-name tag.
    label = _runs(doc)["Alpha"]
    assert [x for _, x, _ in label.glyphs] == pytest.approx(
        [index * label.size * 0.5 for index in range(5)]
    )
    restarted = ReviewSession(session.spec_path, root=tmp_path)
    assert restarted.payload()["svg"] == payload["svg"]
    assert ff.to_pdf(restarted.figure, root=tmp_path) == ff.to_pdf(session.figure, root=tmp_path)
    _apply(session, font="inter")
    assert not ff.resolve(session.figure, root=tmp_path).faces


@pytest.mark.parametrize("style", [{"line_width_pt": float("nan")}, {"unknown": 1}])
def test_saved_style_validation_is_as_strict_as_builder(style: object) -> None:
    wire = _plot().to_json()
    wire["style"] = style
    with pytest.raises((TypeError, ValueError)):
        nodes.from_json(wire)


def test_settings_http_endpoint_guards_requests_and_returns_reproducible_state(
    tmp_path: Path,
) -> None:
    session = _session(tmp_path)
    with _serving(session) as base:
        url = f"{base}/settings"
        revision = session.payload()["state"]["revision"]
        payload = {"revision": revision, "changes": {"line_width_pt": 2}}
        status, body, _ = _post(url, payload)
        assert status == 200
        result = json.loads(body)
        assert result["state"]["settings"]["values"]["line_width_pt"] == 2
        assert result["svg"] == ReviewSession(session.spec_path, root=tmp_path).payload()["svg"]
        saved_bytes = session.spec_path.read_bytes()
        assert _post(url, payload)[0] == 409
        payload["revision"] = result["state"]["revision"]
        assert _post(url, {**payload, "unexpected": 1})[0] == 400
        assert _post(url, payload, host="untrusted.example")[0] == 403
        assert session.spec_path.read_bytes() == saved_bytes


def test_font_discovery_cannot_follow_a_symlink_outside_root(tmp_path: Path) -> None:
    from _fontfactory import build_test_font

    root = tmp_path / "project"
    root.mkdir()
    (root / "fonts").mkdir()
    outside = tmp_path / "outside.ttf"
    outside.write_bytes(build_test_font(family="Outside Sans", width=500))
    (root / "fonts" / "linked.ttf").symlink_to(outside)
    session = _session(root)
    choices = session.payload()["state"]["settings"]["font_options"]
    assert not any(choice["value"] == "fonts/linked.ttf" for choice in choices)
    before = session.spec_path.read_bytes()
    with pytest.raises(RequestError):
        _apply(session, font="fonts/linked.ttf")
    assert session.spec_path.read_bytes() == before


def test_rerunning_the_script_does_not_discard_browser_edits(tmp_path: Path) -> None:
    session = _session(tmp_path)
    spec = tmp_path / "settings-example" / "spec.json"
    _plot().save_spec(tmp_path)
    _apply(session, x_title="Edited in the browser")
    edited = spec.read_bytes()

    with pytest.raises(ValueError, match="changes saved in the browser editor"):
        _plot().save_spec(tmp_path)
    assert spec.read_bytes() == edited

    loaded = ff.Figure.load(spec)
    assert loaded.save_spec(tmp_path) == spec
    assert spec.read_bytes() == edited
    with pytest.raises(ValueError, match="changes saved in the browser editor"):
        _plot().save_spec(tmp_path)

    ff.Figure.load(spec).save_spec(tmp_path, overwrite=True)
    assert json.loads(spec.read_bytes()) == json.loads(edited)
    with pytest.raises(ValueError, match="changes saved in the browser editor"):
        _plot().save_spec(tmp_path)  # the first script still does not know of them
    _plot().save_spec(tmp_path, overwrite=True)
    _plot().save_spec(tmp_path)
    assert json.loads(spec.read_bytes()) != json.loads(edited)


def test_rerunning_the_script_keeps_browser_edits_made_through_a_link(tmp_path: Path) -> None:
    spec = _plot().save_spec(tmp_path)
    shared = spec.rename(tmp_path / "shared.json")
    spec.symlink_to(shared)
    _apply(ReviewSession(spec, root=tmp_path), x_title="Edited in the browser")
    edited = shared.read_bytes()

    with pytest.raises(ValueError, match="changes saved in the browser editor"):
        _plot().save_spec(tmp_path)
    assert shared.read_bytes() == edited

    _plot().save_spec(tmp_path, overwrite=True)
    assert spec.is_symlink() and shared.read_bytes() != edited


def test_a_linked_spec_never_replaces_another_file(tmp_path: Path) -> None:
    spec = _plot().save_spec(tmp_path)
    notes = tmp_path / "shared.json"
    notes.write_text('{"notes": "not a figure"}')
    spec.unlink()
    spec.symlink_to(notes)
    with pytest.raises(ValueError, match="not a saved figure"):
        _plot().save_spec(tmp_path)
    assert notes.read_text() == '{"notes": "not a figure"}'

    # The path of the link, because the editor looks for label positions beside it.
    notes.write_text(json.dumps(_plot().spec().to_wire()))
    assert _plot().save_spec(tmp_path) == spec and spec.is_symlink()


def test_a_broken_spec_can_be_replaced(tmp_path: Path) -> None:
    session = _session(tmp_path)
    _plot().save_spec(tmp_path)
    _apply(session, x_title="Edited in the browser")
    session.spec_path.write_text("{broken")
    with pytest.raises(ValueError, match="overwrite=True"):
        _plot().save_spec(tmp_path)
    _plot().save_spec(tmp_path, overwrite=True)
    ff.Figure.load(session.spec_path)


def test_undoing_every_browser_edit_lets_the_script_save_again(tmp_path: Path) -> None:
    session = _session(tmp_path)
    _apply(session, x_title="Edited in the browser")
    _apply(session, x_title="Horizontal")
    # An older editor ended the file with a new line.
    session.spec_path.write_bytes(session.spec_path.read_bytes() + b"\n")
    _plot().save_spec(tmp_path)


def test_a_deleted_spec_can_be_saved_again(tmp_path: Path) -> None:
    session = _session(tmp_path)
    spec = tmp_path / "settings-example" / "spec.json"
    _plot().save_spec(tmp_path)
    _apply(session, x_title="Edited in the browser")
    spec.unlink()
    for title in ("First", "Second"):
        _plot().guide(axis="x", title=title).save_spec(tmp_path)
        assert title in spec.read_text()


def test_an_edit_saved_while_the_script_waits_is_not_discarded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _session(tmp_path)
    spec = tmp_path / "settings-example" / "spec.json"
    _plot().save_spec(tmp_path)
    lock = builder.exclusive_path_lock

    def edit_first(path: Path) -> object:
        monkeypatch.undo()
        _apply(session, x_title="Edited in the browser")
        return lock(path)

    monkeypatch.setattr(builder, "exclusive_path_lock", edit_first)
    with pytest.raises(ValueError, match="changes saved in the browser editor"):
        _plot().save_spec(tmp_path)
    assert "Edited in the browser" in spec.read_text()
