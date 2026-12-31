from __future__ import annotations

import json
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import finalfigure as ff
from finalfigure import annotation_overrides
from finalfigure._atomic import exclusive_path_lock
from finalfigure.annotation_overrides import (
    AnnotationPosition,
    load_all_annotation_positions,
    reset_annotation_position,
    write_annotation_position,
)
from _themes import theme_reference
from finalfigure.cli import main
from finalfigure.resolve import ResolveError, resolve
from finalfigure.resolve.direct_labels import _direct_label, _load_pins
from finalfigure.reviewserver import ReviewSession
from finalfigure.spec import nodes
from finalfigure.spec.validate import SpecValueError

from _authors import RESOLVE_ROOT, build_pr_scatter_figure
from _server_cases import save_label


def _base_plot() -> ff.FigureBuilder:
    return ff.Figure(
        {"id": ["model-d"], "x": [1.0], "y": [2.0]}, id="annotation-adjustment",
    ).add(ff.point(), key="id", x="x", y="y")


def _minimal_plot() -> ff.FigureBuilder:
    return _base_plot().annotate(ff.direct_labels(id="model-labels", text="id"))


def test_shared_adjustment_spec_round_trips_and_builder_is_immutable() -> None:
    base = _minimal_plot()
    edited = base.annotation_overrides("overrides/annotations.json")

    assert "annotation_overrides" not in base.to_json()
    payload = edited.to_json()
    assert payload["annotation_overrides"] == "overrides/annotations.json"
    assert payload["annotations"][0]["id"] == "model-labels"
    assert nodes.to_json(nodes.from_json(payload)) == payload


def test_legacy_annotation_wire_is_byte_shape_unchanged() -> None:
    plot = _base_plot().annotate(ff.direct_labels(text="id", overrides="legacy.json"))

    payload = plot.to_json()
    assert "annotation_overrides" not in payload
    assert payload["annotations"] == [
        {
            "kind": "direct_label",
            "text": {"field": "id"},
            "from_layer": 0.0,
            "overrides": "legacy.json",
        }
    ]


@pytest.mark.parametrize("annotation_id", ["9labels", "a/b"])
def test_shared_annotation_id_uses_a_stable_identifier_grammar(
    annotation_id: str,
) -> None:
    payload = _minimal_plot().to_json()
    payload["annotations"][0]["id"] = annotation_id

    with pytest.raises(SpecValueError, match=r"\$\.annotations\[0\]\.id"):
        nodes.from_json(payload)


def test_direct_labels_reject_duplicate_ids_and_multiple_owners() -> None:
    payload = _minimal_plot().to_json()
    labels = payload["annotations"]
    labels.append(dict(labels[0]))
    with pytest.raises(SpecValueError, match=r"annotations\[1\].id: duplicate annotation id"):
        nodes.from_json(payload)
    labels[1]["id"] = "secondary-labels"
    with pytest.raises(SpecValueError, match=r"annotations\[1\]: at most one DirectLabel"):
        nodes.from_json(payload)


def test_resolve_rejects_multiple_direct_label_annotations() -> None:
    spec = build_pr_scatter_figure().spec()
    annotations = [
        *(spec.annotations or []),
        ff.direct_labels(text="org"),
    ]

    with pytest.raises(ResolveError) as exc_info:
        resolve(spec.clone(annotations=annotations), root=RESOLVE_ROOT)

    assert "at most one DirectLabel annotation is supported" in str(exc_info.value.__cause__)


def test_shared_and_legacy_direct_label_paths_are_ambiguous() -> None:
    payload = _minimal_plot().annotation_overrides("overrides/annotations.json").to_json()
    payload["annotations"][0]["overrides"] = "legacy.json"

    with pytest.raises(SpecValueError) as exc_info:
        nodes.from_json(payload)

    assert str(exc_info.value) == (
        "spec.json $.annotations[0].overrides: cannot be combined with "
        "annotation_overrides."
    )


def test_shared_sidecar_writes_absolute_sample_and_preserves_other_sections(
    tmp_path: Path,
) -> None:
    path = tmp_path / "annotations.json"
    path.write_text(
        json.dumps({"params": {"radius": 4.0}}),
        encoding="utf-8",
    )

    write_annotation_position(
        path,
        annotation_id="model-labels",
        item_key="model-d",
        dx_pt=5.0,
        dy_pt=-4.0,
    )

    assert json.loads(path.read_text(encoding="utf-8")) == {
        "version": 1,
        "annotations": {
            "model-labels": {
                "model-d": {
                    "position": {
                        "dx_pt": 5.0,
                        "dy_pt": -4.0,
                        "mode": "pin",
                    }
                }
            }
        },
        "params": {"radius": 4.0},
    }
    assert load_all_annotation_positions(path)["model-labels"] == {
        "model-d": AnnotationPosition(dx_pt=5.0, dy_pt=-4.0)
    }

    write_annotation_position(
        path,
        annotation_id="model-labels",
        item_key="model-d",
        dx_pt=7.25,
        dy_pt=1.5,
    )
    assert load_all_annotation_positions(path)["model-labels"]["model-d"] == (
        AnnotationPosition(dx_pt=7.25, dy_pt=1.5)
    )


def test_concurrent_pins_and_resets_preserve_other_items(tmp_path: Path) -> None:
    path = tmp_path / "annotations.json"

    def pin(i: int) -> None:
        write_annotation_position(
            path, annotation_id="labels", item_key=str(i), dx_pt=i, dy_pt=0,
        )

    def edit(i: int) -> None:
        with exclusive_path_lock(path):
            if i % 2:
                pin(i)
            else:
                assert reset_annotation_position(path, annotation_id="labels", item_key=str(i))

    for i in range(0, 16, 2):
        pin(i)
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(edit, range(16)))
    assert load_all_annotation_positions(path)["labels"] == {
        str(i): AnnotationPosition(i, 0) for i in range(1, 16, 2)
    }


def test_shared_item_keys_are_literal_and_reset_removes_empty_owners(
    tmp_path: Path,
) -> None:
    path = tmp_path / "annotations.json"
    write_annotation_position(
        path,
        annotation_id="model-labels",
        item_key="group/model-d",
        dx_pt=5.0,
        dy_pt=-4.0,
    )

    assert "group/model-d" in load_all_annotation_positions(path)["model-labels"]
    assert reset_annotation_position(
        path,
        annotation_id="model-labels",
        item_key="group/model-d",
    )
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "annotations": {},
        "version": 1,
    }
    assert not reset_annotation_position(
        path,
        annotation_id="model-labels",
        item_key="group/model-d",
    )


def test_shared_writer_canonicalizes_to_one_thousandth_of_a_point(
    tmp_path: Path,
) -> None:
    path = tmp_path / "annotations.json"
    write_annotation_position(
        path,
        annotation_id="model-labels",
        item_key="model-d",
        dx_pt=-0.0004,
        dy_pt=1.23456,
    )

    position = load_all_annotation_positions(path)["model-labels"]["model-d"]
    assert position.dx_pt == 0.0
    assert position.dx_pt.hex() == 0.0.hex()
    assert position.dy_pt == 1.235


@pytest.mark.parametrize("changes, message", [
    ({"dx_pt": True}, "dx_pt must be a finite number"),
    ({"mode": "bias"}, "expected 'pin'"),
    ({"rotation": 5.0}, "rotation"),
])
def test_shared_sidecar_rejects_invalid_position(
    tmp_path: Path, changes: dict, message: str,
) -> None:
    position = {"dx_pt": 5.0, "dy_pt": -4.0, "mode": "pin", **changes}
    annotations = {"model-labels": {"model-d": {"position": position}}}
    path = tmp_path / "annotations.json"
    path.write_text(json.dumps({"version": 1, "annotations": annotations}))
    with pytest.raises(ValueError, match=message):
        load_all_annotation_positions(path)["model-labels"]


def test_shared_sidecar_rejects_noninteger_version(tmp_path: Path) -> None:
    path = tmp_path / "annotations.json"
    path.write_text('{"version": 1.0, "annotations": {}}')
    with pytest.raises(ValueError, match="version"):
        load_all_annotation_positions(path)["model-labels"]


def test_repeated_entry_is_rejected_and_the_file_is_left_alone(tmp_path: Path) -> None:
    path = tmp_path / "annotations.json"
    label = '{"items": {"%s": {"position": {"dx_pt": 1, "dy_pt": 2}}}}'
    original = '{"version": 1, "annotations": {"names": %s, "names": %s}}' % (label % "a", label % "b")
    path.write_text(original)
    with pytest.raises(ValueError, match="duplicate JSON key 'names'"):
        write_annotation_position(path, annotation_id="names", item_key="c", dx_pt=3, dy_pt=4)
    assert path.read_text() == original


def test_shared_writer_uses_atomic_boundary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "annotations.json"
    original = '{"params":{"radius":4}}\n'
    path.write_text(original, encoding="utf-8")

    def fail(_path: Path, _payload: bytes) -> None:
        raise OSError("injected atomic failure")

    monkeypatch.setattr(annotation_overrides, "atomic_write", fail)

    with pytest.raises(OSError, match="injected atomic failure"):
        write_annotation_position(
            path,
            annotation_id="model-labels",
            item_key="model-d",
            dx_pt=5.0,
            dy_pt=-4.0,
        )

    assert path.read_text(encoding="utf-8") == original


def test_shared_direct_label_positions_match_legacy_geometry(
    tmp_path: Path,
) -> None:
    legacy = build_pr_scatter_figure().spec()
    direct_label = _direct_label(legacy)
    assert direct_label is not None

    (tmp_path / "fixtures").mkdir()
    shutil.copyfile(
        RESOLVE_ROOT / "fixtures" / "pr_scatter.csv",
        tmp_path / "fixtures" / "pr_scatter.csv",
    )
    write_annotation_position(
        tmp_path / "annotations.json",
        annotation_id="model-labels",
        item_key="Solo/0.810",
        dx_pt=6.0,
        dy_pt=-22.0,
    )
    shared = legacy.clone(
        annotation_overrides="annotations.json",
        annotations=[
            direct_label.clone(id="model-labels", overrides=None)
        ],
    )

    legacy_doc = resolve(legacy, root=RESOLVE_ROOT, theme=theme_reference())
    reloaded_shared = nodes.from_json(nodes.to_json(shared))
    shared_doc = resolve(
        reloaded_shared,
        root=tmp_path,
        theme=theme_reference(),
    )

    assert shared_doc.to_json() == legacy_doc.to_json()


def test_resolver_rejects_a_shared_path_outside_the_root(tmp_path: Path) -> None:
    shared = ff.direct_labels(id="model-labels", text="label")
    with pytest.raises(ValueError, match="must stay within resource root"):
        _load_pins(
            shared,
            tmp_path / "root",
            annotation_overrides="../outside.json",
        )


def test_moved_labels_stay_beside_the_figure_they_belong_to(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    def figure(id_: str) -> ff.FigureBuilder:
        return (ff.Figure({"x": [1, 2], "y": [3, 4]}, id=id_).size(3, 3).annotation_overrides("labels.json")
                .add(ff.point(), x="x", y="y").add(ff.text(id="n", content="n = 2"), x=ff.val(1.5), y=ff.val(3.2))
                .frame(left=40, right=20, top=20, bottom=40))

    def page() -> ff.PageBuilder:
        return ff.page(id="page", size="letter").row([figure("p")], widths=[3], height=3)

    other = figure("other")
    other.save_spec("figures")
    still = other.to_svg()
    for make in (lambda: figure("p"), page):
        for root in (None, "figures", "."):  # where the editor finds images and fonts
            plot = make()
            path = plot.save_spec("figures", overwrite=True)
            before = plot.to_svg()
            save_label(ReviewSession(path, root=root), child_id="p" if make is page else None,
                       annotation_id="n", item_key="n", dx_pt=9.0, dy_pt=0.0)
            moved = plot.to_svg()
            assert moved != before and (path.parent / "labels.json").is_file()
            loaded = type(plot).load(path)
            for again in (plot.to_svg(root="."), loaded.to_svg(), loaded.to_svg(root="."), ReviewSession(path).export("svg").decode()):
                assert again == moved
            assert main(["render", str(path), "-o", "out.svg", *(["--root", root] if root else [])]) == 0
            assert Path("out.svg").read_text() == moved
            assert other.to_svg() == still
            (path.parent / "labels.json").unlink()
    first = figure("p")
    path = first.save_spec("figures", overwrite=True)
    apart = ff.compose([[first, other]]).to_svg()
    write_annotation_position(path.parent / "labels.json", annotation_id="n", item_key="n", dx_pt=9.0, dy_pt=0.0)
    together = ff.compose([[first, other]]).to_svg()
    assert together != apart and together.count(re.search(r'<tspan x="([\d.]+)" y="[\d.]+">n<', first.to_svg())[1]) == 1
    (path.parent / "labels.json").rename("figures/labels.json")  # where an older editor kept it
    with pytest.raises(SpecValueError, match="belongs beside the saved figure; move"):
        first.to_svg()


def test_a_moved_label_may_not_end_up_behind_a_bar(tmp_path: Path) -> None:
    plot = (ff.Figure({"g": ["A", "B"], "v": [5, 8]}).annotation_overrides("labels.json")
            .add(ff.text(id="n", content="n = 20"), x=ff.val("A"), y=ff.val(7)).add(ff.bar(), x="g", y="v")
            .scale(x=ff.band(["A", "B"]), y=ff.linear(domain=(0, 10))).frame(left=40, right=20, top=20, bottom=40))
    plot.resolve(root=tmp_path)
    write_annotation_position(tmp_path / "labels.json", annotation_id="n", item_key="n", dx_pt=0.0, dy_pt=90.0)
    with pytest.raises(ResolveError) as caught:
        plot.resolve(root=tmp_path)
    assert "a text is hidden behind the bar layer" in str(caught.value.__cause__)
