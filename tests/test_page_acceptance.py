"""The approved page still draws exactly as it was approved."""

from __future__ import annotations

import hashlib
import json
import shutil
from io import BytesIO
from pathlib import Path

import pytest
from _page_acceptance import FIXTURE_ID, FIXTURE_ROOT, page_builder
from PIL import Image

import finalfigure as ff
from test_gate import _signoff_problem

README = (FIXTURE_ROOT / "README.md").read_text(encoding="utf-8")
COMMITTED = FIXTURE_ROOT / "review" / f"{FIXTURE_ID}.ours"


def _sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


@pytest.fixture(scope="module")
def page() -> ff.PageBuilder:
    return page_builder()


@pytest.fixture(scope="module")
def drawn(page: ff.PageBuilder) -> dict[str, bytes]:
    geometry = json.dumps(page.resolve(root=FIXTURE_ROOT).to_json(), sort_keys=True, separators=(",", ":"))
    return {
        "ir3": geometry.encode(),
        "svg": page.to_svg(root=FIXTURE_ROOT).encode(),
        "pdf": page.to_pdf(root=FIXTURE_ROOT),
        "html": page.to_html(root=FIXTURE_ROOT).encode(),
    }


def test_the_page_draws_as_approved(drawn: dict[str, bytes]) -> None:
    assert COMMITTED.with_suffix(".ours.pdf").read_bytes() == drawn["pdf"]
    # The SVG and HTML are large, so only their hashes are kept.
    for kind in ("svg", "pdf", "html"):
        assert f"Generated-{kind.upper()}-sha256: {_sha(drawn[kind])}" in README, kind
    digest = _sha("".join(f"{kind} {_sha(payload)}\n" for kind, payload in drawn.items()).encode())
    assert _signoff_problem(README, digest) is None


def test_the_png_has_its_committed_size(page: ff.PageBuilder) -> None:
    # A PNG may differ slightly between platforms, so only its size is compared.
    with (
        Image.open(BytesIO(page.to_png(root=FIXTURE_ROOT))) as fresh,
        Image.open(COMMITTED.with_suffix(".ours.png")) as committed,
    ):
        assert fresh.size == committed.size == (1224, 1584)


def test_a_saved_page_draws_the_same(page: ff.PageBuilder, drawn: dict[str, bytes], tmp_path: Path) -> None:
    path = page.save_spec(tmp_path)
    shutil.copy(FIXTURE_ROOT / "annotations.json", path.parent)
    saved = ff.PageBuilder.load(path)
    assert saved.to_svg(root=FIXTURE_ROOT).encode() == drawn["svg"]
