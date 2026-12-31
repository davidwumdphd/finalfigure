"""Resolved-document composition for independent figure page grids."""

from __future__ import annotations

import itertools
from pathlib import Path

from finalfigure.fonts import inter_static
from finalfigure.geom import Document, FaceRef
from finalfigure.resolve.assembly import Assembly
from finalfigure.resolve.pipeline import ResolveError
from finalfigure.spec.nodes import Compose
from finalfigure.text import font_metrics, measure_pt
from finalfigure.theme import ResolvedTheme, resolve_theme

_PDF_PAGE_LIMIT_PT = 14400.0


def _resolve_compose(
    comp: Compose,
    root: Path,
    theme: ResolvedTheme | None,
) -> Document:
    """Resolve children independently, then assemble one deterministic page."""
    from finalfigure.resolve import resolve  # noqa: PLC0415

    comp.check()
    label_theme = theme if theme is not None else resolve_theme(comp.theme_ref)
    gutter = (
        label_theme.page_margin_pt
        if comp.gutter_pt is None
        else comp.gutter_pt
    )

    resolved_rows: list[list[Document]] = []
    for row_index, row in enumerate(comp.rows):
        resolved_row = []
        for col_index, child in enumerate(row):
            try:
                doc = resolve(child, root=root, theme=theme)
            except Exception as cause:  # noqa: BLE001 - add cell provenance
                raise ResolveError(
                    f"resolving composed child [{row_index},{col_index}]",
                    child.id,
                ) from cause
            resolved_row.append(doc)
        resolved_rows.append(resolved_row)

    ncols = max(len(row) for row in resolved_rows)
    col_widths = [
        max(row[col].width_pt for row in resolved_rows if col < len(row))
        for col in range(ncols)
    ]
    row_heights = [max(doc.height_pt for doc in row) for row in resolved_rows]

    font = inter_static(comp.label_weight)
    size = label_theme.title_size_pt if comp.label_size_pt is None else comp.label_size_pt
    metrics = font_metrics(font)
    line_h = (metrics.typo_ascender - metrics.typo_descender) * size / metrics.upem
    band = 0.0 if comp.labels is None else line_h
    ascender = metrics.typo_ascender * size / metrics.upem

    width_pt = sum(col_widths) + (ncols - 1) * gutter
    height_pt = (
        sum(row_heights) + len(resolved_rows) * band + (len(resolved_rows) - 1) * gutter
    )
    if width_pt > _PDF_PAGE_LIMIT_PT or height_pt > _PDF_PAGE_LIMIT_PT:
        raise ValueError(
            f"composed page {width_pt!r}pt x {height_pt!r}pt exceeds the "
            "14400pt PDF page limit; split the grid or shrink children"
        )

    assembly = Assembly()
    faces: list[FaceRef] = []
    count = itertools.count()
    for row_index, (children, docs) in enumerate(zip(comp.rows, resolved_rows, strict=True)):
        y = sum(row_heights[:row_index]) + row_index * (band + gutter)
        for col_index, (child, doc) in enumerate(zip(children, docs, strict=True)):
            x = sum(col_widths[:col_index]) + col_index * gutter
            assembly.add_panel(child.id, doc, x, y + band, clip=child.page_overflow == "clip")
            faces.extend(doc.faces)
            if comp.labels is None:
                continue
            index = next(count)
            label = str(index + 1) if comp.labels == "1" else chr(ord(comp.labels) + index)
            advance = measure_pt(font, label, size)
            if advance > col_widths[col_index]:
                raise ValueError(
                    f"composed label {label!r} at cell [{row_index},{col_index}] is "
                    f"{advance!r}pt wide, exceeding its {col_widths[col_index]!r}pt column"
                )
            assembly.add_letter(
                child.id, label, x, y + ascender, font=font, font_id="label", size=size,
                color=label_theme.ink, weight=comp.label_weight,
            )
    return assembly.document(width_pt, height_pt, faces=tuple(faces))
