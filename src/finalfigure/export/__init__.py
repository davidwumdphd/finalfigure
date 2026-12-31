import math
from dataclasses import dataclass
from numbers import Real

from finalfigure.geom import Document, GlyphRun, _glyph_runs

FontKey = tuple[str, int]  # a text run's font_id and weight


@dataclass(frozen=True)
class FontSource:
    """A font file for some of a drawing's text, and the names to export it under."""

    font_bytes: bytes
    family: str
    ps_name: str


Fonts = dict[FontKey, FontSource]


def runs_by_font(doc: Document) -> dict[FontKey, list[GlyphRun]]:
    """The text in each font, with the fonts in sorted order."""
    runs: dict[FontKey, list[GlyphRun]] = {}
    for run in _glyph_runs(doc.root):
        runs.setdefault((run.font_id, run.weight), []).append(run)
    return dict(sorted(runs.items()))


def print_size(doc: Document, width_pt: float | None) -> tuple[float, float]:
    if width_pt is None:
        return doc.width_pt, doc.height_pt
    if isinstance(width_pt, bool) or not isinstance(width_pt, Real):
        raise ValueError("width_pt must be a number")
    if not math.isfinite(width_pt) or width_pt <= 0:
        raise ValueError("width_pt must be finite and positive")
    height = doc.height_pt * (width_pt / doc.width_pt)
    if not math.isfinite(height) or round(min(width_pt, height), 3) == 0:
        raise ValueError("width_pt produces an invalid size at 0.001 pt precision")
    return width_pt, height
