"""Page editing preserves physical sizes, child identity, and reproducible exports."""

from __future__ import annotations

import io
import json
import urllib.request
from pathlib import Path

import pytest
from pypdf import PdfReader

from _marks_cases import _walk
from _server_cases import _post, _serving, label_edit, save_label
import finalfigure as ff
from finalfigure import geom
from finalfigure.annotation_overrides import write_annotation_position
from finalfigure.figureserver import RequestError
from finalfigure.reviewserver import ReviewSession
from finalfigure.spec.builder import load_spec


IDS = ("first", "second", "third", "fourth")


def _child(child_id: str) -> ff.FigureBuilder:
    return (
        ff.Figure({"id": ["p", "q"], "text": ["P", "Q"],
                   "x": [0.3, 0.7], "y": [0.4, 0.6]}, id=child_id)
        .add(ff.line(width=1.25), key="id", x="x", y="y")
        .add(ff.point(r=2), key="id", x="x", y="y")
        .scale(x=ff.linear(domain=[0, 1], ticks=[0, 1], tick_labels=["0", "1"]),
               y=ff.linear(domain=[0, 1], ticks=[0, 1], tick_labels=["0", "1"]))
        .frame(left=32, right=15, top=15, bottom=32)
        .guide(axis="x", title="X")
        .guide(axis="y", title="Y")
        .style(label_size_pt=7, tick_label_size_pt=6, title_size_pt=7,
               axis_width_pt=0.75, leader_width_pt=0.5)
        .annotate(ff.direct_labels(id="names", text="text", from_layer=1))
        .annotation_overrides(f"{child_id}.json")
    )


def _page() -> ff.PageBuilder:
    return (
        ff.page(size="letter", margins=0.5, row_gap=0.25, labels="A", id="assembly")
        .row([_child("first"), _child("second")], widths=[3.25, 3.25], height=2.4, gap=0.5)
        .row([_child("third"), _child("fourth")], widths=[3.25, 3.25], height=2.4, gap=0.5)
    )


def _session(root: Path, page: ff.PageBuilder | None = None) -> ReviewSession:
    (root / "assembly").mkdir()
    for child_id in IDS:
        write_annotation_position(root / "assembly" / f"{child_id}.json", annotation_id="names",
                                  item_key="p", dx_pt=8, dy_pt=-8)
    return ReviewSession((page or _page()).save_spec(root), root=root)


def _apply(session: ReviewSession, **changes: object) -> dict:
    return session.page_settings(
        revision=session.payload()["state"]["revision"], changes=changes,
    )


def _letters(doc: geom.Document) -> dict[str, str]:
    return {group.id.removeprefix("panel-label/"): item.text
            for group, item in _walk(doc.root)
            if group.id.startswith("panel-label/") and isinstance(item, geom.GlyphRun)}


def _placements(doc: geom.Document) -> dict[str, geom.Pos]:
    return {group.id.removeprefix("fig/"): position for position, group in doc.root.items
            if isinstance(group, geom.Group) and group.role == "figure"}


def _pins(root: Path) -> dict[str, bytes]:
    return {child_id: (root / "assembly" / f"{child_id}.json").read_bytes() for child_id in IDS}


def _item(state: dict, child_id: str) -> dict:
    return next(item for item in state["items"]
                if item["child_id"] == child_id and item["item_key"] == "p")


def test_page_grid_deducts_margins_and_gutters_before_resolving_children(tmp_path: Path) -> None:
    session = _session(tmp_path)
    payload = _apply(session, columns=3, margin_in=0.5, column_gap_in=0.25,
                     row_gap_in=0.25, panel_height_in=2, panel_letters="none",
                     width_in=8.5, height_in=11)
    doc = ff.resolve(load_spec(session.spec_path), root=tmp_path)
    assert (doc.width_pt, doc.height_pt) == (612, 792)
    width = (612 - 2 * 36 - 2 * 18) / 3
    assert width == 168
    assert [len(row.cells) for row in session.figure.rows] == [3, 1]
    for row in session.figure.rows:
        for cell in row.cells:
            assert cell.figure.size.width_pt() == width
            assert cell.figure.size.height_pt() == 144
    positions = _placements(doc)
    assert positions == {
        "first": geom.Pos(36, 36), "second": geom.Pos(222, 36),
        "third": geom.Pos(408, 36), "fourth": geom.Pos(36, 198),
    }
    assert _letters(doc) == {}
    assert payload["state"]["page_settings"]["values"]["columns"] == 3


def test_panel_order_moves_semantic_children_and_renumbers_letters(tmp_path: Path) -> None:
    session = _session(tmp_path)
    pins = _pins(tmp_path)
    before = ff.resolve(load_spec(session.spec_path), root=tmp_path)
    old_slots = list(_placements(before).values())
    order = ["fourth", "first", "third", "second"]
    payload = _apply(session, panel_order=order, panel_letters="a")
    doc = ff.resolve(load_spec(session.spec_path), root=tmp_path)
    assert list(_placements(doc)) == order
    assert list(_placements(doc).values()) == old_slots
    assert _letters(doc) == dict(zip(order, "abcd", strict=True))
    assert [panel["id"] for panel in payload["state"]["page_settings"]["panels"]] == order
    assert _pins(tmp_path) == pins
    assert all(cell.figure.size.width_pt() == 234 for row in session.figure.rows for cell in row.cells)
    restarted = ReviewSession(session.spec_path, root=tmp_path)
    assert restarted.payload()["svg"] == payload["svg"]
    assert ff.to_pdf(load_spec(restarted.spec_path), root=tmp_path) == ff.to_pdf(load_spec(session.spec_path), root=tmp_path)


def test_resizing_panels_recomputes_geometry_without_scaling_text_or_strokes(tmp_path: Path) -> None:
    session = _session(tmp_path)
    before = ff.resolve(load_spec(session.spec_path), root=tmp_path)
    before_items = session.payload()["state"]
    pins = _pins(tmp_path)
    payload = _apply(session, columns=1, panel_height_in=1.8, panel_letters="none")
    after = ff.resolve(load_spec(session.spec_path), root=tmp_path)
    before_sizes = {item.size for group, item in _walk(before.root)
                    if isinstance(item, geom.GlyphRun) and not group.id.startswith("panel-label/")}
    after_sizes = {item.size for _, item in _walk(after.root) if isinstance(item, geom.GlyphRun)}
    assert before_sizes == after_sizes == {6, 7}
    for doc in (before, after):
        paths = [item for group, item in _walk(doc.root)
                 if group.role == "mark" and isinstance(item, geom.Path)]
        assert paths and all(path.stroke.width == 1.25 for path in paths)
        assert all(max(symbol.path.points[::2]) - min(symbol.path.points[::2]) == 4
                   for symbol in doc.symbols)
    assert _pins(tmp_path) == pins
    first = _item(payload["state"], "first")
    assert first["offset"] == _item(before_items, "first")["offset"]
    assert first["anchor"] != _item(before_items, "first")["anchor"]
    assert first["saved"] is True
    edited = save_label(session, child_id="first", annotation_id="names", item_key="p",
                          dx_pt=10, dy_pt=-10,
                          revision=payload["state"]["revision"])
    assert _item(edited["state"], "first")["offset"] == {"dx_pt": 10, "dy_pt": -10}
    assert (tmp_path / "assembly" / "second.json").read_bytes() == pins["second"]


@pytest.mark.parametrize("changes", [
    {"columns": True},
    {"height_in": float("nan")},
    {"panel_order": ["first", "first", "third", "fourth"]},
])
def test_bad_page_settings_preserve_spec_pins_and_session(tmp_path: Path, changes: dict) -> None:
    session = _session(tmp_path)
    before = session.spec_path.read_bytes(), _pins(tmp_path), session.payload()["state"], session.payload()["svg"]
    with pytest.raises(RequestError) as rejected:
        _apply(session, **changes)
    assert rejected.value.status == 400
    after = session.spec_path.read_bytes(), _pins(tmp_path), session.payload()["state"], session.payload()["svg"]
    assert after == before


def test_page_settings_reject_physical_overflow_atomically(tmp_path: Path) -> None:
    session = _session(tmp_path)
    before = session.spec_path.read_bytes(), _pins(tmp_path), session.payload()["state"], session.payload()["svg"]
    with pytest.raises(RequestError, match="render|fit|page"):
        _apply(session, columns=1, panel_height_in=10)
    assert (session.spec_path.read_bytes(), _pins(tmp_path), session.payload()["state"], session.payload()["svg"]) == before


def test_stale_page_session_cannot_overwrite_or_drag_old_geometry(tmp_path: Path) -> None:
    session = _session(tmp_path)
    other = ReviewSession(session.spec_path, root=tmp_path)
    outdated = other.payload()["state"]
    payload = _apply(session, column_gap_in=0.25)
    saved = session.spec_path.read_bytes(), _pins(tmp_path)
    for stale in (session, other):
        with pytest.raises(RequestError) as rejected:
            stale.page_settings(revision=outdated["revision"], changes={"margin_in": 0.75})
        assert rejected.value.status == 409
    with pytest.raises(RequestError) as rejected:
        other.save(**label_edit(
            outdated, child_id="first", annotation_id="names", item_key="p", dx_pt=10, dy_pt=-10,
        ))
    assert rejected.value.status == 409
    assert (session.spec_path.read_bytes(), _pins(tmp_path)) == saved
    assert ReviewSession(session.spec_path, root=tmp_path).payload()["svg"] == payload["svg"]


def test_custom_page_fonts_survive_page_edit_restart_and_exports(tmp_path: Path) -> None:
    from _fontfactory import build_test_font

    regular, bold = tmp_path / "regular.ttf", tmp_path / "bold.ttf"
    regular.write_bytes(build_test_font(family="Page Proof", width=500))
    bold.write_bytes(build_test_font(family="Page Proof", width=500, weight=700, ps_name="PageProof-Bold"))
    session = _session(tmp_path, _page().font(regular, bold, root=tmp_path))
    payload = _apply(session, margin_in=0.6, panel_letters="a")
    restarted = ReviewSession(session.spec_path, root=tmp_path)
    doc = ff.resolve(load_spec(restarted.spec_path), root=tmp_path)
    assert {face.family for face in doc.faces} == {"Page Proof"}
    assert {face.weight for face in doc.faces} == {400, 700}
    assert restarted.payload()["svg"] == payload["svg"]
    pdf = ff.to_pdf(load_spec(restarted.spec_path), root=tmp_path)
    reader = PdfReader(io.BytesIO(pdf))
    assert tuple(float(value) for value in reader.pages[0].mediabox) == (0, 0, 612, 792)
    assert all(letter in reader.pages[0].extract_text() for letter in "abcd")
    svg = ff.to_svg(load_spec(restarted.spec_path), root=tmp_path)
    assert "data-ff-" not in svg
    assert pdf == ff.to_pdf(load_spec(session.spec_path), root=tmp_path)


def test_page_http_settings_and_downloads_use_saved_geometry(tmp_path: Path) -> None:
    session = _session(tmp_path)
    with _serving(session) as base:
        status, body, _ = _post(f"{base}/page-settings", {
            "revision": session.payload()["state"]["revision"],
            "changes": {"panel_letters": "a"},
        })
        assert status == 200, body
        assert json.loads(body)["state"]["page_settings"]["values"]["panel_letters"] == "a"
        for extension, content_type, expected in (
            ("svg", "image/svg+xml", ff.to_svg(load_spec(session.spec_path), root=tmp_path).encode()),
            ("pdf", "application/pdf", ff.to_pdf(load_spec(session.spec_path), root=tmp_path)),
        ):
            with urllib.request.urlopen(f"{base}/export.{extension}", timeout=20) as response:
                assert response.status == 200
                assert response.headers["Content-Type"].startswith(content_type)
                assert response.headers["Content-Disposition"].startswith("attachment;")
                assert response.read() == expected
                assert b"data-ff-" not in expected


def test_letter_sequence_change_preserves_authored_letter_style_and_overrides(tmp_path: Path) -> None:
    from finalfigure.spec.nodes import page_to_json

    page = _page().spec()
    letters = page.panel_letters.clone(prefix="(", suffix=")", size_pt=12,
                                      weight=400, color="#123456", gap_pt=8)
    first_row = page.rows[0].clone(cells=[
        page.rows[0].cells[0].clone(panel_label="Custom"),
        page.rows[0].cells[1].clone(panel_label=None),
    ])
    page = page.clone(panel_letters=letters, rows=[first_row, page.rows[1]])
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(page_to_json(page)))
    session = ReviewSession(spec_path, root=tmp_path)
    payload = _apply(session, panel_letters="a")
    for attribute in ("prefix", "suffix", "size_pt", "weight", "color", "gap_pt", "placement"):
        assert getattr(session.figure.panel_letters, attribute) == getattr(letters, attribute)
    assert _letters(ff.resolve(load_spec(session.spec_path), root=tmp_path)) == {
        "first": "Custom", "third": "(c)", "fourth": "(d)",
    }
    assert [panel["label"] for panel in payload["state"]["page_settings"]["panels"]] == [
        "Custom", None, "(c)", "(d)",
    ]


def test_three_column_choice_survives_restart_with_two_panels(tmp_path: Path) -> None:
    page = ff.page(size="letter", margins=0.5, labels="A").row(
        [_child("first"), _child("second")], widths=[3.25, 3.25], height=2.4, gap=0.5,
    )
    session = _session(tmp_path, page)
    _apply(session, columns=3, column_gap_in=0.25)
    restarted = ReviewSession(session.spec_path, root=tmp_path)
    assert restarted.payload()["state"]["page_settings"]["values"]["columns"] == 3
    assert len(restarted.figure.rows[0].cells) == 2
    assert all(cell.figure.size.width_pt() == 168 for cell in restarted.figure.rows[0].cells)
    assert list(_placements(ff.resolve(load_spec(restarted.spec_path), root=tmp_path))) == ["first", "second"]
