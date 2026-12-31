"""The committed figures, how each was accepted, and how the tests draw them."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from _authors import RESOLVE_ROOT, build_pr_scatter_figure
from _cartesian import CARTESIAN, FIGURES
from finalfigure import FigureBuilder, geom
from finalfigure.api import _fonts
from finalfigure.export.svg import render_svg
from finalfigure.fonts import inter_faces
from finalfigure.resolve import resolve

TESTS = Path(__file__).resolve().parent
ORACLE_IR3 = TESTS / "oracle" / "rung2" / "rung2.geom.json"
# The labeled scatter has no reference drawing. A person approved the geometry above, and
# the approval is recorded here.
ORACLE_README = ORACLE_IR3.parent / "README.md"
VISUAL = {"density-line", "smooth-lines", "boxplot-basic", "violin-basic", "contour-basic"}


@dataclass(frozen=True)
class Fixture:
    """``parity`` is measured against a reference drawing; a person approved ``visual`` by eye."""

    id: str
    acceptance: Literal["oracle", "parity", "visual"]

    @property
    def folder(self) -> Path:
        return CARTESIAN / self.id

    @property
    def readme(self) -> str:
        return (self.folder / "README.md").read_text(encoding="utf-8")

    def author(self) -> FigureBuilder:
        return build_pr_scatter_figure() if self.acceptance == "oracle" else FIGURES[self.id]()

    def build(self) -> geom.Document:
        # Only the labeled scatter reads files, and these are where it reads them.
        return resolve(self.author().spec(), root=RESOLVE_ROOT)


FIXTURES = {
    "precision-recall": Fixture("precision-recall", "oracle"),
    **{name: Fixture(name, "visual" if name in VISUAL else "parity") for name in FIGURES},
}


def build_doc(name: str) -> geom.Document:
    return FIXTURES[name].build()


def dump_ir3(name: str) -> str:
    return json.dumps(build_doc(name).to_json(), sort_keys=True, indent=2)


def dump_svg(name: str) -> str:
    return render_doc_svg(build_doc(name))


def render_doc_svg(doc: geom.Document, *, include_review_metadata: bool = False) -> str:
    """A drawing in the packaged Inter, with the marks the editor adds if asked."""
    return render_svg(doc, _fonts(doc, inter_faces()), include_review_metadata=include_review_metadata)
