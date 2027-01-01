"""Comparison plots built entirely with finalfigure's public Python interface."""

import json
from hashlib import sha256
from typing import Literal, cast

import finalfigure as ff

__all__ = ["paired", "intervals"]


def paired(
    plot: ff.FigureBuilder,
    *,
    row: str,
    before: str,
    after: str,
    label: str | None = None,
    label_at: Literal["before", "after"] = "after",
) -> ff.FigureBuilder:
    """Connect two measurements per row. Optional labels follow the chosen endpoint."""
    if label_at not in ("before", "after"):
        raise ValueError("label_at must be 'before' or 'after'")

    plot = plot.add(
        ff.segment(ink="#8d99ab", width=1.6), key=row, x=before, x2=after, y=row
    )
    for role, field, fill in (
        ("before", before, "#265fa6"),
        ("after", after, "#c7501d"),
    ):
        plot = plot.add(ff.point(fill=fill, r=4), key=row, x=field, y=row)
        if label is not None and role == label_at:
            # The index locates this point today. The ID owns edits across rebuilds.
            index = len(cast(ff.FigureSpec, plot.spec()).layers) - 1
            fields = json.dumps([row, field, label], separators=(",", ":")).encode()
            identity = f"paired.{role}.{sha256(fields).hexdigest()[:16]}"
            plot = plot.annotate(
                ff.direct_labels(text=label, id=identity, from_layer=index)
            )
    return plot


def intervals(plot: ff.FigureBuilder, *, by: str, value: str) -> ff.FigureBuilder:
    """Draw a point at each group mean and a bar spanning one SD on either side."""
    stats = ff.summary(value, by, error="sd")
    return plot.add(ff.segment(cap=7), stats, x=by, y="low", y2="high").add(
        ff.point(), stats, x=by, y="center"
    )
