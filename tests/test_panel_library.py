"""Adding and removing Page panels keeps source figures and saved pins intact."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

import finalfigure as ff
from finalfigure import geom
from finalfigure.annotation_overrides import write_annotation_position
from _server_cases import _post, _serving, _state, save_label
from finalfigure.figureserver import RequestError
from finalfigure.reviewserver import ReviewSession
from finalfigure.spec.builder import PageBuilder, load_spec


IDS = ("first", "second", "third")


def _figure(root: Path, panel_id: str) -> ff.FigureBuilder:
    data = b"id,text,x,y\np,Point,0.3,0.4\nq,Other,0.7,0.6\n"
    (root / "data" / f"{panel_id}.csv").write_bytes(data)
    return (
        ff.Figure(ff.RefData(path=f"data/{panel_id}.csv", format="csv",
                            sha256=hashlib.sha256(data).hexdigest(),
                            dtypes={"id": "str", "text": "str", "x": "f64", "y": "f64"}),
                  id=panel_id)
        .size(3.25, 2.4, unit="in")
        .add(ff.line(width=1), key="id", x="x", y="y")
        .add(ff.point(r=2), key="id", x="x", y="y")
        .scale(x=ff.linear(domain=[0, 1], ticks=[0, 1], tick_labels=["0", "1"]),
               y=ff.linear(domain=[0, 1], ticks=[0, 1], tick_labels=["0", "1"]))
        .frame(left=32, right=15, top=15, bottom=32)
        .guide(axis="x", title="X").guide(axis="y", title="Y")
        .style(label_size_pt=7, tick_label_size_pt=6, title_size_pt=7)
        .annotate(ff.direct_labels(id="names", text="text", from_layer=1))
        .annotation_overrides(f"pins/{panel_id}.json")
    )


def _fixture(root: Path) -> tuple[Path, Path]:
    for name in ("data", "sources", "assembly/pins"):
        (root / name).mkdir(parents=True)
    figures = {}
    for panel_id in IDS:
        figure = _figure(root, panel_id)
        figures[panel_id] = figure
        (root / "sources" / f"{panel_id}.json").write_text(json.dumps(figure.to_json()))
        write_annotation_position(root / "assembly" / "pins" / f"{panel_id}.json", annotation_id="names",
                                  item_key="p", dx_pt=8, dy_pt=-8)
    page = ff.page(size="letter", margins=0.5, row_gap=0.25, labels="A", id="assembly").row(
        [figures["first"], figures["second"]], widths=[3.5, 3.5], height=2.4, gap=0.5,
    )
    path = page.save_spec(root)
    library = root / "library.json"
    library.write_text(json.dumps({"version": 1, "panels": [
        {"spec": f"sources/{panel_id}.json", "title": f"Panel {panel_id}"} for panel_id in IDS
    ]}))
    return path, library


def _session(root: Path) -> ReviewSession:
    spec, library = _fixture(root)
    return ReviewSession(spec, root=root, library=library)


def _apply(session: ReviewSession, action: str, panel_id: str) -> dict:
    return session.page_panels(revision=session.payload()["state"]["revision"],
                               action=action, panel_id=panel_id)


def _contents(session: ReviewSession) -> list[str]:
    return [cell.figure.id for row in session.figure.rows for cell in row.cells]


def _resources(root: Path) -> dict[str, bytes]:
    return {str(path.relative_to(root)): path.read_bytes()
            for folder in ("sources", "assembly/pins", "data") for path in (root / folder).iterdir()
            if path.suffix in {".json", ".csv"}}


def _positions(doc: geom.Document) -> dict[str, geom.Pos]:
    return {group.id.removeprefix("fig/"): position for position, group in doc.root.items
            if isinstance(group, geom.Group) and group.role == "figure"}


def test_remove_readd_preserves_source_resources_pins_and_slot_geometry(tmp_path: Path) -> None:
    session = _session(tmp_path)
    resources = _resources(tmp_path)
    initial = session.payload()["svg"]
    _apply(session, "remove", "second")
    assert _contents(session) == ["first"]
    assert session.payload()["state"]["page_settings"]["values"]["columns"] == 2
    assert session.figure.rows[0].cells[0].figure.size.width_pt() == 252
    assert _resources(tmp_path) == resources
    assert next(panel for panel in session.payload()["state"]["panel_library"]["panels"]
                if panel["id"] == "second")["in_page"] is False
    reopened = ReviewSession(session.spec_path, root=tmp_path, library=tmp_path / "library.json")
    assert _contents(reopened) == ["first"]
    payload = _apply(reopened, "add", "second")
    assert _contents(reopened) == ["first", "second"]
    assert _resources(tmp_path) == resources
    assert reopened.payload()["svg"] == initial
    item = next(item for item in payload["state"]["items"]
                if item["child_id"] == "second" and item["item_key"] == "p")
    assert item["saved"] is True and item["offset"] == {"dx_pt": 8, "dy_pt": -8}
    rebuilt = ReviewSession(session.spec_path, root=tmp_path, library=tmp_path / "library.json")
    assert _contents(rebuilt) == ["first", "second"]
    assert rebuilt.export("svg") == ff.to_svg(load_spec(reopened.spec_path), root=tmp_path).encode()
    assert rebuilt.export("pdf") == ff.to_pdf(load_spec(reopened.spec_path), root=tmp_path)


def test_adding_third_panel_reflows_to_next_row_without_resizing_existing_slots(tmp_path: Path) -> None:
    session = _session(tmp_path)
    original = ff.resolve(load_spec(session.spec_path), root=tmp_path)
    before_positions = _positions(original)
    resources = _resources(tmp_path)
    _apply(session, "add", "third")
    assert _contents(session) == list(IDS)
    assert [len(row.cells) for row in session.figure.rows] == [2, 1]
    assert [row.gap_pt for row in session.figure.rows] == [36, 36]
    assert all(cell.figure.size.width_pt() == 252 for row in session.figure.rows for cell in row.cells)
    positions = _positions(ff.resolve(load_spec(session.spec_path), root=tmp_path))
    assert positions["first"] == before_positions["first"]
    assert positions["second"] == before_positions["second"]
    assert positions["third"].x == positions["first"].x
    assert positions["third"].y > positions["first"].y + 172.8 + 18
    assert _resources(tmp_path) == resources
    payload = save_label(session, child_id="third", annotation_id="names", item_key="p", dx_pt=10, dy_pt=-10)
    assert next(item for item in payload["state"]["items"]
                if item["child_id"] == "third" and item["item_key"] == "p")["offset"] == {
                    "dx_pt": 10, "dy_pt": -10,
                }


@pytest.mark.parametrize("action,panel_id", [("add", "first"), ("remove", "third")])
def test_invalid_panel_actions_leave_page_and_all_resources_unchanged(
    tmp_path: Path, action: str, panel_id: str,
) -> None:
    session = _session(tmp_path)
    before = session.spec_path.read_bytes(), _resources(tmp_path), session.payload()["svg"], session.payload()["state"]
    with pytest.raises(RequestError) as rejected:
        _apply(session, action, panel_id)
    assert rejected.value.status == 400
    assert (session.spec_path.read_bytes(), _resources(tmp_path), session.payload()["svg"], session.payload()["state"]) == before


def test_removing_last_panel_is_rejected_without_removing_any_files(tmp_path: Path) -> None:
    session = _session(tmp_path)
    _apply(session, "remove", "second")
    before = session.spec_path.read_bytes(), _resources(tmp_path), session.payload()["svg"]
    with pytest.raises(RequestError):
        _apply(session, "remove", "first")
    assert (session.spec_path.read_bytes(), _resources(tmp_path), session.payload()["svg"]) == before


def test_stale_panel_mutation_cannot_overwrite_a_new_page(tmp_path: Path) -> None:
    session = _session(tmp_path)
    other = ReviewSession(session.spec_path, root=tmp_path, library=tmp_path / "library.json")
    revision = session.payload()["state"]["revision"]
    _apply(session, "add", "third")
    before = session.spec_path.read_bytes(), _resources(tmp_path)
    for stale in (session, other):
        with pytest.raises(RequestError) as rejected:
            stale.page_panels(revision=revision, action="remove", panel_id="second")
        assert rejected.value.status == 409
    assert (session.spec_path.read_bytes(), _resources(tmp_path)) == before


@pytest.mark.parametrize("manifest", [
    {"version": 2, "panels": []},
    {"version": 1, "panels": [{"spec": "../escape.json", "title": "Escape"}]},
    {"version": 1, "panels": [{"spec": "sources/first.json", "title": "One"},
                          {"spec": "sources/first.json", "title": "Duplicate"}]},
])
def test_invalid_library_manifests_fail_without_mutating_inputs(tmp_path: Path, manifest: dict) -> None:
    spec, library = _fixture(tmp_path)
    library.write_text(json.dumps(manifest))
    before = spec.read_bytes(), library.read_bytes(), _resources(tmp_path)
    with pytest.raises((TypeError, ValueError)):
        ReviewSession(spec, root=tmp_path, library=library)
    assert (spec.read_bytes(), library.read_bytes(), _resources(tmp_path)) == before


def test_symlinked_source_outside_root_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    spec, library = _fixture(root)
    outside = tmp_path / "external.json"
    outside.write_bytes((root / "sources" / "third.json").read_bytes())
    (root / "sources" / "link.json").symlink_to(outside)
    library.write_text(json.dumps({"version": 1, "panels": [
        {"spec": "sources/link.json", "title": "Linked source"},
    ]}))
    with pytest.raises(ValueError):
        ReviewSession(spec, root=root, library=library)


def test_panel_mutation_http_route_is_strict_and_downloads_follow_page(tmp_path: Path) -> None:
    session = _session(tmp_path)
    with _serving(session) as base:
        def post(payload: dict) -> tuple[int, str]:
            return _post(f"{base}/page-panels", payload)[:2]

        revision = session.payload()["state"]["revision"]
        status, body = post({"revision": revision, "action": "add", "panel_id": "third"})
        assert status == 200, body
        body = json.loads(body)
        assert [panel["id"] for panel in body["state"]["page_settings"]["panels"]] == list(IDS)
        updated = body["state"]["revision"]
        before = session.spec_path.read_bytes()
        assert post({"revision": updated, "action": "remove", "panel_id": "third", "extra": 1})[0] == 400
        assert post({"revision": revision, "action": "remove", "panel_id": "third"})[0] == 409
        assert session.spec_path.read_bytes() == before
        assert session.export("svg") == ff.to_svg(load_spec(session.spec_path), root=tmp_path).encode()
        assert b"data-ff-" not in session.export("svg")


def test_library_rejects_source_resource_aliases_before_a_mutation(tmp_path: Path) -> None:
    spec, library = _fixture(tmp_path)
    source = tmp_path / "sources" / "third.json"
    wire = json.loads(source.read_text())
    wire["annotation_overrides"] = "first.json"  # beside it, the saved figure of another panel
    source.write_text(json.dumps(wire))
    before = spec.read_bytes(), library.read_bytes(), _resources(tmp_path)
    with pytest.raises(ValueError):
        ReviewSession(spec, root=tmp_path, library=library)
    assert (spec.read_bytes(), library.read_bytes(), _resources(tmp_path)) == before


@pytest.mark.parametrize("changed_file", ["sources/third.json", "library.json"])
def test_source_or_manifest_drift_is_rejected_without_changing_saved_page(tmp_path: Path, changed_file: str) -> None:
    session = _session(tmp_path)
    revision = session.payload()["state"]["revision"]
    path = tmp_path / changed_file
    wire = json.loads(path.read_text())
    if changed_file == "library.json":
        wire["panels"][2]["title"] = "Revised source title"
    else:
        wire["id"] = "revised-third"
    path.write_text(json.dumps(wire))
    before = session.spec_path.read_bytes(), path.read_bytes(), _resources(tmp_path)
    with pytest.raises(RequestError):
        session.page_panels(revision=revision, action="add", panel_id="third")
    assert (session.spec_path.read_bytes(), path.read_bytes(), _resources(tmp_path)) == before
    state = session.payload()["state"]["panel_library"]
    assert state["available"] is False
    assert state["reason"]


def test_added_panel_inherits_page_font_and_theme_without_rewriting_source(tmp_path: Path) -> None:
    from _fontfactory import build_test_font

    spec, library = _fixture(tmp_path)
    regular, bold = tmp_path / "regular.ttf", tmp_path / "bold.ttf"
    regular.write_bytes(build_test_font(family="Library Proof", width=500, ps_name="LibraryProof-Regular"))
    bold.write_bytes(build_test_font(family="Library Proof", width=500, weight=700, ps_name="LibraryProof-Bold"))
    PageBuilder.load(spec).font(regular, bold, root=tmp_path).save_spec(tmp_path)
    session = ReviewSession(spec, root=tmp_path, library=library)
    resources = _resources(tmp_path)
    _apply(session, "add", "third")
    added = session.figure.rows[-1].cells[-1].figure
    assert added.id == "third"
    assert added.fonts == session.figure.fonts
    assert added.theme_ref == session.figure.theme_ref
    assert _resources(tmp_path) == resources
    doc = ff.resolve(load_spec(session.spec_path), root=tmp_path)
    assert {face.family for face in doc.faces} == {"Library Proof"}
    assert session.export("pdf") == ff.to_pdf(load_spec(session.spec_path), root=tmp_path)
    assert session.export("svg") == ff.to_svg(load_spec(session.spec_path), root=tmp_path).encode()


def test_adding_a_panel_that_overflows_page_keeps_saved_page_and_library_intact(tmp_path: Path) -> None:
    spec, library = _fixture(tmp_path)
    page = PageBuilder.load(spec)
    wire = page.to_json()
    for row in wire["rows"]:
        for cell in row["cells"]:
            cell["figure"]["size"] = {"w": 252.0, "h": 468.0, "unit": "pt"}
    spec.write_text(json.dumps(wire))
    session = ReviewSession(spec, root=tmp_path, library=library)
    before = spec.read_bytes(), library.read_bytes(), _resources(tmp_path), session.payload()["svg"]
    with pytest.raises(RequestError):
        _apply(session, "add", "third")
    assert (spec.read_bytes(), library.read_bytes(), _resources(tmp_path), session.payload()["svg"]) == before


@pytest.mark.parametrize("replacement", ["duplicate-id", "page-source"])
def test_library_requires_distinct_figure_ids_and_figure_sources(tmp_path: Path, replacement: str) -> None:
    spec, library = _fixture(tmp_path)
    source = tmp_path / "sources" / "third.json"
    wire = json.loads(source.read_text())
    if replacement == "duplicate-id":
        wire["id"] = "first"
    else:
        wire = json.loads(spec.read_text())
    source.write_text(json.dumps(wire))
    before = spec.read_bytes(), source.read_bytes()
    with pytest.raises(ValueError):
        ReviewSession(spec, root=tmp_path, library=library)
    assert (spec.read_bytes(), source.read_bytes()) == before


@pytest.mark.parametrize("entries", [[], [{"spec": "sources/third.json", "title": "Third"}]])
def test_removing_a_page_child_not_in_the_manifest_is_rejected_atomically(
    tmp_path: Path, entries: list[dict],
) -> None:
    spec, library = _fixture(tmp_path)
    library.write_text(json.dumps({"version": 1, "panels": entries}))
    session = ReviewSession(spec, root=tmp_path, library=library)
    resources = _resources(tmp_path)
    assert session.payload()["state"]["panel_library"]["available"] is True
    saved_spec, svg = session.spec_path.read_bytes(), session.payload()["svg"]
    with pytest.raises(RequestError, match="library before adding or removing") as rejected:
        _apply(session, "remove", "second")
    assert rejected.value.status == 400
    assert _contents(session) == ["first", "second"]
    assert (session.spec_path.read_bytes(), session.payload()["svg"]) == (saved_spec, svg)
    assert _resources(tmp_path) == resources


def test_library_survives_http_state_refresh_after_other_session_changes_page(tmp_path: Path) -> None:
    session = _session(tmp_path)
    other = ReviewSession(session.spec_path, root=tmp_path, library=tmp_path / "library.json")
    with _serving(session) as base:
        _apply(other, "add", "third")
        state = _state(base)
        assert state["panel_library"]["available"] is True
        assert all(panel["in_page"] for panel in state["panel_library"]["panels"])
        assert [panel["id"] for panel in state["panel_library"]["panels"]] == list(IDS)
        _apply(session, "remove", "third")
        assert _contents(session) == ["first", "second"]


def test_a_panel_put_back_keeps_the_changes_made_to_it(tmp_path: Path) -> None:
    page_path, library = _fixture(tmp_path)
    session = ReviewSession(page_path, root=tmp_path, library=library)
    state = session.payload()["state"]
    state = session.page_style(revision=state["revision"], child_id="first", changes={"x_title": "Revised"})["state"]
    state = session.page_panels(revision=state["revision"], action="remove", panel_id="first")["state"]
    view = session.page_panels(revision=state["revision"], action="add", panel_id="first")
    assert "Revised" in view["svg"]


def test_a_panel_put_back_keeps_its_title_and_letter(tmp_path: Path) -> None:
    page_path, library = _fixture(tmp_path)
    page = ff.PageBuilder.load(page_path).spec()
    row = page.rows[0]
    titled = row.cells[0].clone(title="Treatment", panel_label="Q")
    changed = page.clone(rows=[row.clone(cells=[titled, *row.cells[1:]]), *page.rows[1:]])
    page_path.write_text(json.dumps(changed.to_wire()))
    session = ReviewSession(page_path, root=tmp_path, library=library)
    state = session.payload()["state"]
    state = session.page_panels(revision=state["revision"], action="remove", panel_id="first")["state"]
    session.page_panels(revision=state["revision"], action="add", panel_id="first")
    cell = next(cell for row in ff.PageBuilder.load(page_path).spec().rows for cell in row.cells
                if cell.figure.id == "first")
    assert (cell.title, cell.panel_label) == ("Treatment", "Q")
