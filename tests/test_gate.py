"""Acceptance of each committed figure: against its reference drawing, or by a person's review.

A review covers exact bytes. Its README holds "Verdict: pass" and a hash of what was seen,
so a drawing that changes needs a new review.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path

import pytest
from _authors import RESOLVE_ROOT
from _compare import differences
from _registry import FIXTURES, ORACLE_IR3, ORACLE_README, Fixture, build_doc, dump_ir3, dump_svg

import finalfigure as ff
from finalfigure.spec.data import load_ref

PARITY = [name for name, fx in FIXTURES.items() if fx.acceptance == "parity"]
VISUAL = [name for name, fx in FIXTURES.items() if fx.acceptance == "visual"]

_VERDICT_PASS = re.compile(
    r"^[ \t]*(?:- |\*\*)?verdict(?: \([^)\n]*\))?:[ \t]*pass(?:\*\*.*)?[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)
_APPROVED_SHA = re.compile(r"^Approved-(?:visual|oracle|page)-sha256:\s*([0-9a-fA-F]{64})\s*$", re.MULTILINE)
_MARKER_DIGEST = re.compile(r"--ff[0-9a-f]{8}\b")


@pytest.mark.parametrize("name", FIXTURES)
def test_gate_pdf_same_run_byte_identical(name: str) -> None:
    doc = build_doc(name)
    assert ff.to_pdf(doc) == ff.to_pdf(doc)


def test_gate_f0_oracle_byte_identical() -> None:
    recorded = ORACLE_IR3.read_text(encoding="utf-8")
    assert dump_ir3("precision-recall") == recorded
    # Saved label positions follow their points when the rows of the file are turned around.
    spec = FIXTURES["precision-recall"].author().spec()
    columns = load_ref(spec.data, RESOLVE_ROOT).columns
    turned = ff.InlineData(columns={c.name: c.values[::-1] for c in columns}, dtypes={c.name: c.dtype for c in columns})
    drawing = ff.resolve(spec.clone(data=turned), root=RESOLVE_ROOT)
    assert json.dumps(drawing.to_json(), sort_keys=True, indent=2) == recorded


def _reference(name: str) -> dict:
    return json.loads((FIXTURES[name].folder / "baseline" / f"{name}.centroids.json").read_text())


@pytest.mark.parametrize("name", PARITY)
def test_gate_reference_parity(name: str) -> None:
    assert differences(build_doc(name), _reference(name)) == []
    assert _VERDICT_PASS.search(FIXTURES[name].readme), f"{name}: no recorded 'Verdict: pass'"


@pytest.mark.parametrize(("name", "path", "value", "found"), [
    ("point-series", ("marks", "Alpha/2024-01-01", 1), 172.0, "'Alpha/2024-01-01' is 2.50 pt away"),
    ("point-series", ("marks", "extra"), [1.0, 1.0], "mark 'extra' is in one drawing only"),
    ("line-series", ("vertices", "Alpha", 3, 0), 0.0, "mark 'Alpha' is"),
    ("line-series", ("vertices", "Alpha"), [[41.0, 169.5]], "mark 'Alpha' has 8 points, not 1"),
    ("line-series", ("plot_rect", 2), 300.0, "the plot area is 360 by 220 pt, not 300 by 220"),
    ("line-series", ("text", 0, 0), "Januar", "text 'Januar' (axis) is in one drawing only"),
])
def test_gate_reports_every_kind_of_difference(name: str, path: tuple, value: object, found: str) -> None:
    reference = part = copy.deepcopy(_reference(name))
    for key in path[:-1]:
        part = part[key]
    part[path[-1]] = value
    assert any(found in line for line in differences(build_doc(name), reference))


def _signoff_problem(readme: str, actual_sha: str) -> str | None:
    """Why the recorded human verdict does not cover the active drawing, or None if it does."""
    if not _VERDICT_PASS.search(readme):
        return "no recorded 'Verdict: pass'"
    approved = _APPROVED_SHA.search(readme)
    if approved is None:
        return "no 'Approved-...-sha256: <hex>' line naming what was reviewed"
    if approved[1].lower() != actual_sha:
        return f"sign-off covers {approved[1][:8]}, not {actual_sha[:8]}; review again and record the new hash"
    return None


def review_svg(name: str) -> str:
    """Our side of a review pair.

    Marker names end in a digest of the marker's own shape, which the rest of the file
    already holds, so a verdict covers the drawing without them.
    """
    return _MARKER_DIGEST.sub("", dump_svg(name))


def _review_pair_sha(fx: Fixture) -> str:
    """One hash for both sides of the review, so neither can change on its own."""
    ours = fx.folder / "review" / f"{fx.id}.ours.svg"
    reference, = [path for path in ours.parent.glob("*.svg") if path != ours]
    current = review_svg(fx.id).encode()
    assert ours.read_bytes() == current, f"{fx.id}: SVG differs from the committed review pair"
    sides = [hashlib.sha256(side).digest() for side in (current, reference.read_bytes())]
    return hashlib.sha256(
        b"finalfigure-visual-approval-v1\0current-svg\0" + sides[0] + b"\0reference-svg\0" + sides[1]
    ).hexdigest()


@pytest.mark.parametrize("name", VISUAL)
def test_gate_visual_signoff_covers_active_render_and_reference(name: str) -> None:
    assert _signoff_problem(FIXTURES[name].readme, _review_pair_sha(FIXTURES[name])) is None


def _file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_gate_f0_signoff_covers_active_oracle() -> None:
    assert _signoff_problem(ORACLE_README.read_text(encoding="utf-8"), _file_sha(ORACLE_IR3)) is None


def test_gate_signoff_check_has_teeth() -> None:
    sha = "a" * 64
    signed = f"**Verdict: pass** (reviewer)\n\nApproved-visual-sha256: {sha}\n"
    assert _signoff_problem(signed, sha) is None
    assert _signoff_problem(signed, "b" * 64) is not None
    assert _signoff_problem("Verdict: pass\n", sha) is not None
    assert _signoff_problem(signed.replace("Verdict:", "Reviewer verdict pending\nAutomation:"), sha) is not None
