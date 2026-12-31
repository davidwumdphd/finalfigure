"""Assemble finished panels into one drawing at their own size.

``page()`` lays out figures it can resolve again, and saves them. A plate only places what is
already drawn: no panel is scaled or resolved to fit, so type keeps its size.
"""

from __future__ import annotations

import math
import string
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from finalfigure.api import resolve
from finalfigure.fonts import inter_static
from finalfigure.geom import Document, Group
from finalfigure.ink import document_ink, page_overflow
from finalfigure.resolve.assembly import Assembly
from finalfigure.spec.builder import FigureBuilder
from finalfigure.spec.nodes import Figure
from finalfigure.text import glyph_bounds, font_metrics, shape
from finalfigure.theme import hex_rgb

_TOL_PT = 0.01
_LETTER_WEIGHT = 700

Panel = FigureBuilder | Figure | Document


@dataclass(frozen=True, slots=True)
class PlateRow:
    """Panels side by side. A list of panels in one place is stacked top to bottom.

    ``letters`` go to the left of each panel or above it. ``align="center"`` centers the
    panels in the space the first letter leaves, and that letter stays at the left edge.
    """

    panels: Sequence[Panel | Sequence[Panel]]
    gap: float = 0.0
    stack_gap: float = 0.0
    align: Literal["left", "center"] = "left"
    letters: Literal["beside", "above"] = "beside"

    def __post_init__(self) -> None:
        if not self.panels or any(isinstance(cell, Sequence) and not cell for cell in self.panels):
            raise ValueError("a plate row and each of its stacks need at least one panel")
        if self.align not in ("left", "center"):
            raise ValueError(f"plate row align must be 'left' or 'center', got {self.align!r}")
        if self.letters not in ("beside", "above"):
            raise ValueError(f"plate row letters must be 'beside' or 'above', got {self.letters!r}")


def _letter_ink(letter: str, size: float) -> tuple[float, float]:
    """How far a letter reaches left of its position and above its baseline."""
    font = inter_static(_LETTER_WEIGHT)
    bounds = glyph_bounds(font, shape(font, letter).glyphs[0][0])
    assert bounds is not None
    scale = size / font_metrics(font).upem
    return max(0.0, -bounds[0]) * scale, bounds[3] * scale


def _drawn(panel: Panel, root: str | Path | None) -> Document:
    doc = panel if isinstance(panel, Document) else resolve(panel, root=root)
    if doc.faces:
        raise ValueError(f"plate panel {doc.root.id!r} uses a custom font; plates support packaged Inter only")
    return doc


def plate(
    rows: Sequence[PlateRow],
    *,
    width: float,
    height: float | None = None,
    id: str = "plate",
    row_gap: float = 0.0,
    letter_size: float = 14.0,
    letter_space: float = 14.0,
    letter_baseline: float | None = None,
    letter_color: str = "#000000",
    root: str | Path | None = None,
) -> Document:
    """Place panels in rows on a page ``width`` wide, lettered a, b, c in reading order.

    ``letter_space`` is the room each letter gets, to the left of its panel or above it.
    ``letter_baseline`` is measured from the top of that room; left out, a capital would line
    up with the top, or the tallest letter used if that is higher. Without ``height`` the page ends at the last panel. Every length is in the
    units of the panels, which is points unless they were drawn for ``width_pt=``.
    """
    lengths = {"width": width, "letter_size": letter_size} | ({} if height is None else {"height": height})
    for label, value in lengths.items():
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"plate {label} must be a positive number, got {value!r}")
    if not math.isfinite(letter_space) or letter_space < 0:
        raise ValueError(f"plate letter_space must be zero or more, got {letter_space!r}")
    names = iter(string.ascii_lowercase)
    count = sum(len(cell) if isinstance(cell, Sequence) else 1 for row in rows for cell in row.panels)
    baseline = letter_baseline
    if baseline is None:
        baseline = max(_letter_ink(letter, letter_size)[1] for letter in "H" + string.ascii_lowercase[:count])
    assembly = Assembly()
    top = bottom = 0.0

    for index, row in enumerate(rows):
        if index:
            top = bottom + row_gap
        beside, above = (letter_space, 0.0) if row.letters == "beside" else (0.0, letter_space)
        stacks = [
            [_drawn(panel, root) for panel in (cell if isinstance(cell, Sequence) else [cell])]
            for cell in row.panels
        ]
        widths = [max(doc.width_pt for doc in stack) for stack in stacks]
        used = sum(widths) + len(widths) * beside + (len(widths) - 1) * row.gap
        if used > width + _TOL_PT:
            raise ValueError(f"plate row {index + 1} needs {used:g} of width, and the plate is {width:g} wide")
        shift = (width - used) / 2 if row.align == "center" else 0.0
        left = 0.0
        for column, (stack, stack_width) in enumerate(zip(stacks, widths, strict=True)):
            x = left + beside + shift
            y = top
            for doc in stack:
                name = next(names, None)
                if name is None:
                    raise ValueError("a plate holds at most 26 panels")
                assembly.add_panel(name, doc, x, y + above)
                letter_x = (left if column == 0 else x - beside) + _letter_ink(name, letter_size)[0]
                assembly.add_letter(
                    name, name, letter_x, y + baseline, font=inter_static(_LETTER_WEIGHT),
                    font_id="plate-letter", size=letter_size, color=hex_rgb(letter_color),
                    weight=_LETTER_WEIGHT,
                )
                bottom = max(bottom, y + above + doc.height_pt)
                y += above + doc.height_pt + row.stack_gap
            left += beside + stack_width + row.gap
    if height is not None and bottom > height + _TOL_PT:
        raise ValueError(f"the plate's panels need {bottom:g} of height, and the plate is {height:g} high")
    page_height = bottom if height is None else height
    for pos, letter in assembly.letters:
        ink = document_ink(Document(width, page_height, Group("root", id, ((pos, letter),))))
        if any(amount > _TOL_PT for amount in ink.overflow(0.0, 0.0, width, page_height)):
            raise ValueError(
                f"plate letter {letter.id.removeprefix('panel-label/')!r} runs off the page; "
                "adjust letter_size or letter_baseline"
            )
    drawn = assembly.document(width, page_height, id=id)
    if any(amount > _TOL_PT for amount in page_overflow(drawn)):
        raise ValueError("a panel draws outside its own page, which would run off the plate")
    return drawn
