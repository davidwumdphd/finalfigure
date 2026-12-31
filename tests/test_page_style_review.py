"""Page style inheritance remains semantic, scoped, saved, and exportable."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from _marks_cases import _walk
import finalfigure as ff
from _server_cases import _post, _serving
from finalfigure import geom
from finalfigure.annotation_overrides import write_annotation_position
from finalfigure.figureserver import RequestError
from finalfigure.reviewserver import ReviewSession
from finalfigure.spec.builder import load_spec


def _child(child_id: str, *, area: bool = False) -> ff.FigureBuilder:
    plot = ff.Figure({"id": ["p", "q"], "text": ["P", "Q"],
                      "x": [0.3, 0.7], "y": [0.4, 0.6]}, id=child_id)
    plot = plot.add(ff.area() if area else ff.line(width=1.25), key="id", x="x", y="y")
    plot = (
        plot.add(ff.point(r=2), key="id", x="x", y="y")
        .add(ff.text(content="Note", size=8), x=ff.val(0.5), y=ff.val(0.8))
        .scale(x=ff.linear(domain=[0, 1], ticks=[0, 1], tick_labels=["0", "1"]),
               y=ff.linear(domain=[0, 1], ticks=[0, 1], tick_labels=["0", "1"]))
        .frame(left=50, right=20, top=20, bottom=50)
        .guide(axis="x", title="X").guide(axis="y", title="Y")
    )
    if not area:
        plot = plot.annotate(ff.direct_labels(id="names", text="text", from_layer=1))
    return plot.annotation_overrides(f"{child_id}.json")


def _page() -> ff.PageBuilder:
    return ff.page(size="letter", margins=0.5, row_gap=0.25, labels="A", id="style-page").row(
        [_child("one"), _child("two")], widths=[3.5, 3.5], height=2.5, gap=0.5,
    )


def _session(root: Path, page: ff.PageBuilder | None = None) -> ReviewSession:
    (root / "style-page").mkdir()
    for child in ("one", "two"):
        write_annotation_position(root / "style-page" / f"{child}.json", annotation_id="names",
                                  item_key="p", dx_pt=10, dy_pt=-10)
    return ReviewSession((page or _page()).save_spec(root), root=root)


def _apply(session: ReviewSession, child_id: str | None = None, **changes: object) -> dict:
    return session.page_style(revision=session.payload()["state"]["revision"],
                              child_id=child_id, changes=changes)


def _groups(session: ReviewSession) -> dict[str, geom.Group]:
    doc = ff.resolve(load_spec(session.spec_path), root=session.root)
    return {group.id.removeprefix("fig/"): group for _, group in doc.root.items
            if isinstance(group, geom.Group) and group.role == "figure"}


def _runs(group: geom.Group) -> dict[str, geom.GlyphRun]:
    return {item.text: item for _, item in _walk(group) if isinstance(item, geom.GlyphRun)}


def _panel_state(state: dict, child_id: str) -> dict:
    return next(panel for panel in state["page_style"]["panels"] if panel["id"] == child_id)


def _pins(root: Path) -> tuple[bytes, bytes]:
    return (root / "style-page" / "one.json").read_bytes(), (root / "style-page" / "two.json").read_bytes()


def test_panel_override_survives_global_change_and_null_restores_inheritance(tmp_path: Path) -> None:
    session = _session(tmp_path)
    _apply(session, label_size_pt=8, line_width_pt=2)
    _apply(session, "one", label_size_pt=12, line_width_pt=3)
    payload = _apply(session, label_size_pt=10, line_width_pt=1.5)
    groups = _groups(session)
    assert _runs(groups["one"])["P"].size == 12
    assert _runs(groups["two"])["P"].size == 10
    assert set(_panel_state(payload["state"], "one")["overrides"]) == {"label_size_pt", "line_width_pt"}
    assert _panel_state(payload["state"], "two")["overrides"] == []
    restarted = ReviewSession(session.spec_path, root=tmp_path)
    assert _runs(_groups(restarted)["one"])["P"].size == 12
    payload = _apply(restarted, "one", label_size_pt=None, line_width_pt=None)
    assert _runs(_groups(restarted)["one"])["P"].size == 10
    assert _panel_state(payload["state"], "one")["overrides"] == []
    assert not restarted.figure.rows[0].cells[0].figure.style
    _apply(restarted, label_size_pt=11)
    assert all(_runs(group)["P"].size == 11 for group in _groups(restarted).values())


def test_axis_changes_are_scoped_to_selected_panel(tmp_path: Path) -> None:
    session = _session(tmp_path)
    before = _groups(session)
    pins = _pins(tmp_path)
    payload = _apply(session, "one", x_title="Revised X", x_max=2,
                     x_ticks=[0, 1, 2], x_tick_format="percent", y_show_grid=False)
    after = _groups(session)
    assert after["two"] == before["two"]
    assert after["one"] != before["one"]
    assert {"Revised X", "200%"} <= _runs(after["one"]).keys()
    assert "Revised X" not in _runs(after["two"])
    assert _panel_state(payload["state"], "one")["values"]["x_max"] == 2
    assert _panel_state(payload["state"], "two")["values"]["x_max"] == 1
    assert _pins(tmp_path) == pins


def test_font_change_is_shared_and_keeps_numeric_override_ownership(tmp_path: Path) -> None:
    from _fontfactory import build_test_font

    fonts = tmp_path / "fonts"
    fonts.mkdir()
    (fonts / "regular.ttf").write_bytes(build_test_font(family="Shared Proof", width=500,
                                                       ps_name="SharedProof-Regular"))
    (fonts / "bold.ttf").write_bytes(build_test_font(family="Shared Proof", width=500, weight=700,
                                                    ps_name="SharedProof-Bold"))
    session = _session(tmp_path)
    _apply(session, label_size_pt=9)
    _apply(session, "one", label_size_pt=10)
    payload = _apply(session, font="fonts/regular.ttf")
    doc = ff.resolve(load_spec(session.spec_path), root=tmp_path)
    assert {face.family for face in doc.faces} == {"Shared Proof"}
    assert all(cell.figure.fonts == session.figure.fonts for row in session.figure.rows for cell in row.cells)
    assert _panel_state(payload["state"], "one")["overrides"] == ["label_size_pt"]
    for child_id, size in (("one", 10), ("two", 9)):
        run = _runs(_groups(session)[child_id])["Note"]
        assert run.size == size
        assert [x for _, x, _ in run.glyphs] == pytest.approx([i * size * 0.5 for i in range(4)])
    restarted = ReviewSession(session.spec_path, root=tmp_path)
    assert restarted.export("pdf") == session.export("pdf")
    _apply(session, font="inter")
    assert not session.figure.fonts
    assert all(not cell.figure.fonts for row in session.figure.rows for cell in row.cells)


def test_new_library_panel_inherits_page_style_without_rewriting_source_or_pins(tmp_path: Path) -> None:
    source = tmp_path / "third.json"
    source.write_text(json.dumps(_child("three").to_json()))
    library = tmp_path / "library.json"
    library.write_text(json.dumps({"version": 1, "panels": [{"spec": "third.json", "title": "Third"}]}))
    plain = _session(tmp_path)
    session = ReviewSession(plain.spec_path, root=tmp_path, library=library)
    source_bytes, pins = source.read_bytes(), _pins(tmp_path)
    _apply(session, label_size_pt=11, line_width_pt=2.5)
    session.page_panels(revision=session.payload()["state"]["revision"], action="add", panel_id="three")
    assert _runs(_groups(session)["three"])["P"].size == 11
    assert not session.figure.rows[-1].cells[-1].figure.style
    assert source.read_bytes() == source_bytes and _pins(tmp_path) == pins
    assert not (tmp_path / "three.json").exists()


@pytest.mark.parametrize("child_id,changes", [
    (None, {"x_title": "Not global"}),
    ("one", {"font": "inter"}),
    ("missing", {"label_size_pt": 9}),
])
def test_invalid_scoped_settings_leave_spec_pins_and_session_unchanged(
    tmp_path: Path, child_id: str | None, changes: dict,
) -> None:
    session = _session(tmp_path)
    before = session.spec_path.read_bytes(), _pins(tmp_path), session.payload()["svg"], session.payload()["state"]
    with pytest.raises(RequestError) as rejected:
        _apply(session, child_id, **changes)
    assert rejected.value.status == 400
    assert (session.spec_path.read_bytes(), _pins(tmp_path), session.payload()["svg"], session.payload()["state"]) == before


def test_unrenderable_page_style_is_rejected_atomically(tmp_path: Path) -> None:
    session = _session(tmp_path)
    before = session.spec_path.read_bytes(), _pins(tmp_path), session.payload()["svg"]
    with pytest.raises(RequestError, match="outside the physical page"):
        _apply(session, label_size_pt=200)
    assert (session.spec_path.read_bytes(), _pins(tmp_path), session.payload()["svg"]) == before


def test_stale_page_style_revision_cannot_overwrite_new_settings(tmp_path: Path) -> None:
    session = _session(tmp_path)
    other = ReviewSession(session.spec_path, root=tmp_path)
    revision = session.payload()["state"]["revision"]
    _apply(session, label_size_pt=9)
    saved = session.spec_path.read_bytes()
    for stale in (session, other):
        with pytest.raises(RequestError) as rejected:
            stale.page_style(revision=revision, child_id="one", changes={"label_size_pt": 12})
        assert rejected.value.status == 409
    assert session.spec_path.read_bytes() == saved


def test_page_style_http_scopes_and_strict_body(tmp_path: Path) -> None:
    session = _session(tmp_path)
    with _serving(session) as base:
        def post(revision: str, child_id: str | None, size: int, **extra: object) -> int:
            body = {"revision": revision, "child_id": child_id,
                    "changes": {"label_size_pt": size}, **extra}
            return _post(f"{base}/page-style", body)[0]

        revision = session.payload()["state"]["revision"]
        assert post(revision, None, 9) == 200
        assert post(session.payload()["state"]["revision"], "one", 12) == 200
        assert _runs(_groups(session)["one"])["P"].size == 12
        assert _runs(_groups(session)["two"])["P"].size == 9
        assert post(session.payload()["state"]["revision"], None, 10, extra=1) == 400
        assert post(revision, None, 10) == 409
        assert session.export("svg") == ff.to_svg(load_spec(session.spec_path), root=tmp_path).encode()


def test_mixed_page_reports_unsupported_defaults_but_allows_supported_panel_edits(tmp_path: Path) -> None:
    page = ff.page(size="letter", margins=0.5, labels="A").row(
        [_child("one"), _child("two", area=True)], widths=[3.5, 3.5], height=2.5, gap=0.5,
    )
    session = _session(tmp_path, page)
    state = session.payload()["state"]["page_style"]
    assert state["available"] is True
    assert "'two'" in state["reason"]
    assert _panel_state(session.payload()["state"], "one")["reason"] is None
    assert _panel_state(session.payload()["state"], "two")["reason"]
    before = _groups(session)["two"]
    _apply(session, "one", label_size_pt=9)
    assert _runs(_groups(session)["one"])["P"].size == 9
    assert _groups(session)["two"] == before
    saved = session.spec_path.read_bytes()
    with pytest.raises(RequestError):
        _apply(session, label_size_pt=10)
    with pytest.raises(RequestError):
        _apply(session, "two", label_size_pt=10)
    assert session.spec_path.read_bytes() == saved
