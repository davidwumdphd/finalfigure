"""Exercise the installed recipes and a separate, extension-free reader."""

import argparse
from importlib.util import find_spec
from pathlib import Path
from shutil import copyfile
from typing import Literal

import finalfigure as ff

FORMATS = ("svg", "pdf", "png", "html")
REFERENCE = Path(__file__).with_name("fixtures") / "paired-0.1.0a1"


def author(out: Path) -> None:
    from finalfigure_comparisons import intervals, paired

    out.mkdir()
    rows = ["Atlas", "Birch", "Cobalt", "Delta", "Ember"]
    data = {
        "model": rows,
        "before": [15, 26, 33, 21, 48],
        "after": [42, 47, 23, 38, 56],
        "later": [25, 41, 47, 23, 39],
        "tag": ["", "", "C", "", ""],
    }
    base = (
        ff.Figure(data, id="changes")
        .scale(y=ff.band(rows))
        .guide(axis="x", title="Score")
        .guide(axis="y", title="")
        .size(3.25, 2.3)
        .annotation_overrides("positions.json")
    )
    groups = ff.Figure(
        {"set": ["A"] * 4 + ["B"] * 4, "value": [2, 3, 5, 4, 4, 5, 7, 6]},
        id="groups",
    )
    changes = paired(base, row="model", before="before", after="after", label="tag")
    for plot in (changes, intervals(groups, by="set", value="value").size(3.25, 2.3)):
        folder = plot.save(out).parent
        for ext in FORMATS:
            plot.savefig(folder / f"author.{ext}")

    # An extra layer puts the before point at the after point's old index.
    rotated_rows = {k: v[1:] + v[:1] for k, v in data.items()}
    shifted = ff.Figure(rotated_rows, id="changes").add(
        ff.rule(), x=ff.val(30), key="reference"
    )
    missing = ff.Figure({k: v[:2] + v[3:] for k, v in data.items()}, id="changes")
    variants: list[
        tuple[str, ff.FigureBuilder, str, str, Literal["before", "after"]]
    ] = [
        ("shifted", shifted, "before", "after", "after"),
        ("rebound", base, "before", "later", "after"),
        ("switched", base, "after", "before", "before"),
        ("absent", missing, "before", "after", "after"),
    ]
    for name, source, before, after, endpoint in variants:
        variant = paired(
            source,
            row="model",
            before=before,
            after=after,
            label="tag",
            label_at=endpoint,
        )
        variant.annotation_overrides("positions.json").save(out / name)
    print("Authored both recipes and four rebuilds")


def reader(out: Path) -> None:
    from finalfigure.reviewserver import ReviewSession

    def state_of(review: ReviewSession) -> dict:
        state = review.payload()["state"]
        assert isinstance(state, dict) and "resolve_error" not in state
        return state

    def check_saved_label(path: Path) -> None:
        state = state_of(ReviewSession(path))
        (edit,) = state["adjustments"]
        (label,) = state["items"]
        assert edit["resolved"] and label["saved"], f"{path}: Cobalt edit not applied"
        assert label["item_key"] == "Cobalt"
        assert label["offset"] == {"dx_pt": -12, "dy_pt": -10}
        doc = ff.Figure.load(path).to_json()
        layer = doc["layers"][int(doc["annotations"][0]["from_layer"])]
        assert layer["channels"]["x"]["field"] == "after"

    assert find_spec("finalfigure_comparisons") is None, "use the reader environment"
    work = out / "review"
    work.mkdir()

    # A fresh edit alone would pass even if the recipe changed every annotation ID.
    check_saved_label(REFERENCE / "spec.json")
    rebuilt = work / "rebuilt"
    rebuilt.mkdir()
    copyfile(REFERENCE / "positions.json", rebuilt / "positions.json")
    check_saved_label(copyfile(out / "changes/spec.json", rebuilt / "spec.json"))
    print("The original and rebuilt figures both use the saved 0.1.0a1 edit")

    for name in ("changes", "groups"):
        folder = out / name
        plot = ff.Figure.load(folder / "spec.json")
        for ext in FORMATS:
            copy = plot.savefig(work / f"{name}.{ext}")
            assert copy.read_bytes() == (folder / f"author.{ext}").read_bytes(), copy
    print("All author and reader exports match byte for byte")

    spec = copyfile(out / "changes/spec.json", work / "spec.json")
    session = ReviewSession(spec)
    initial = state_of(session)
    (item,) = initial["items"]
    assert item["item_key"] == "Cobalt" and item["editable"]
    session.save(
        revision=initial["revision"],
        child_id=None,
        annotation_id=item["annotation_id"],
        item_key="Cobalt",
        expected_offset=None,
        dx_pt=-12,
        dy_pt=-10,
    )
    positions = work / "positions.json"
    pin = positions.read_bytes()
    edited = session.export("svg")
    assert edited != (work / "changes.svg").read_bytes()
    assert edited == ff.Figure.load(spec).to_svg().encode()
    assert session.export("pdf") == ReviewSession(spec).export("pdf")

    # These variants use the current recipe and the edit just made in this run.
    check_saved_label(
        copyfile(out / "shifted/changes/spec.json", work / "shifted.json")
    )
    for name in ("rebound", "switched", "absent"):
        variant = copyfile(out / name / "changes/spec.json", work / f"{name}.json")
        state = state_of(ReviewSession(variant))
        (edit,) = state["adjustments"]
        assert not edit["resolved"] and not any(i["saved"] for i in state["items"])
    assert positions.read_bytes() == pin and ReviewSession(spec).export("svg") == edited

    # The page editor can resize both panels, including the summarized layer.
    page = ff.page(id="page", size="letter", margins=0.75, labels="A").row(
        [ff.Figure.load(spec), ff.Figure.load(out / "groups/spec.json")],
        widths=[3.25, 3.25],
        height=2.3,
        gap=0.5,
    )
    (work / "page").mkdir()
    copyfile(positions, work / "page/positions.json")
    path = page.save(work)
    editor = ReviewSession(path)
    editor.page_settings(
        revision=state_of(editor)["revision"], changes={"columns": 1, "width_in": 7.25}
    )
    reopened = ReviewSession(path)
    resized = state_of(reopened)
    assert [p["width_in"] for p in resized["page_settings"]["panels"]] == [5.75, 5.75]
    assert reopened.export("pdf") == ff.PageBuilder.load(path).to_pdf()
    (moved,) = resized["items"]
    assert moved["anchor"]["x_pt"] != item["anchor"]["x_pt"]
    assert moved["saved"] and moved["offset"] == {"dx_pt": -12, "dy_pt": -10}
    print(
        "Label edits survived reordering, reopening and resizing without changing target"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("author", "reader"))
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    (author if args.mode == "author" else reader)(args.out.resolve())
