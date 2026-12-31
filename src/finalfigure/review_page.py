"""The page settings the browser editor shows and changes: the panel grid, and shared styles."""

from __future__ import annotations

import math
from pathlib import Path

from finalfigure.resolve.page import _panel_label
from finalfigure.resolve.style import validate_style_figure
from finalfigure.review_settings import (
    PANEL_SETTINGS, SIZES, apply_settings, chosen_fonts, edit_style, figures_of, font_state, panel_values,
    read_changes, style_values, unavailable_reason,
)
from finalfigure.spec.builder import _rewrite_page_children
from finalfigure.spec.nodes import Figure, Page, PageRow, PanelLetters, PhysicalSize
from finalfigure.spec.properties import Enum, Float, Int, List, Property, Str

_LETTERS = {"A": "upper", "a": "lower", "1": "decimal"}
_LAYOUT: dict[str, Property] = {
    "columns": Int(ge=1, le=3),
    "margin_in": Float(ge=0), "column_gap_in": Float(ge=0), "row_gap_in": Float(ge=0),
    "panel_height_in": Float(gt=0), "width_in": Float(gt=0), "height_in": Float(gt=0),
    "panel_letters": Enum(*_LETTERS, "none"),
    "panel_order": List(Str()),
}
# Changing one of these lays every panel out again at one size.
_GRID_NAMES = {
    "columns": "number of columns", "margin_in": "margins",
    "column_gap_in": "column gap", "panel_height_in": "panel height",
}
GRID = tuple(_GRID_NAMES)


def _common(values: list[float]) -> float | None:
    return values[0] if all(value == values[0] for value in values) else None


def layout_values(page: Page) -> dict[str, object]:
    """The page's layout settings. One that differs between panels or rows is None."""
    figures = figures_of(page)
    gap = _common([row.gap_pt for row in page.rows])
    columns = max(len(row.cells) for row in page.rows)
    width = _common([figure.size.width_pt() for figure in figures])
    if width is not None and gap is not None:
        # Two panels can sit in a grid of three columns, which their width shows.
        inner = page.size.width_pt() - sum(page.margins_pt[:2])
        ratio = (inner + gap) / (width + gap)
        if columns <= round(ratio) <= 3 and math.isclose(ratio, round(ratio), abs_tol=1e-9):
            columns = round(ratio)
    letters = page.panel_letters
    return {
        "columns": columns if columns <= 3 else None,
        "margin_in": _common([value / 72.0 for value in page.margins_pt]),
        "column_gap_in": None if gap is None else gap / 72.0,
        "row_gap_in": page.row_gap_pt / 72.0,
        "panel_height_in": _common([figure.size.height_pt() / 72.0 for figure in figures]),
        "panel_letters": "none" if letters is None else next(
            token for token, sequence in _LETTERS.items() if sequence == letters.sequence
        ),
        "width_in": page.size.width_pt() / 72.0,
        "height_in": page.size.height_pt() / 72.0,
    }


def layout_state(page: Figure | Page) -> dict[str, object]:
    if not isinstance(page, Page):
        return {"available": False}
    letters = page.panel_letters
    cells = [cell for row in page.rows for cell in row.cells]
    return {
        "available": True,
        "values": layout_values(page),
        "panels": [
            {
                "id": cell.figure.id,
                "label": None if letters is None else _panel_label(letters, cell, index),
                "width_in": cell.figure.size.width_pt() / 72.0,
                "height_in": cell.figure.size.height_pt() / 72.0,
            }
            for index, cell in enumerate(cells)
        ],
    }


def apply_layout(page: Figure | Page, changes: object) -> Page:
    if not isinstance(page, Page):
        raise ValueError("Page settings require a saved Page specification")
    changes = read_changes(changes, _LAYOUT)
    values = layout_values(page) | changes
    cells = [cell for row in page.rows for cell in row.cells]
    if "panel_order" in changes:
        by_id = {cell.figure.id: cell for cell in cells}
        if sorted(changes["panel_order"]) != sorted(by_id):
            raise ValueError("panel_order must list every existing panel id exactly once")
        cells = [by_id[name] for name in changes["panel_order"]]
        # Rows keep their lengths, and each panel keeps its size and its own label.
        rest = iter(cells)
        page = page.clone(rows=[
            row.clone(cells=[next(rest) for _ in row.cells]) for row in page.rows
        ])
    if changes.keys() & {"width_in", "height_in"}:
        page = page.clone(size=PhysicalSize(values["width_in"], values["height_in"]))
    if "margin_in" in changes:
        page = page.clone(margins_pt=[changes["margin_in"] * 72.0] * 4)
    if "row_gap_in" in changes:
        page = page.clone(row_gap_pt=changes["row_gap_in"] * 72.0)
    if "panel_letters" in changes:
        sequence = _LETTERS.get(changes["panel_letters"])
        page = page.clone(panel_letters=(
            None if sequence is None else (page.panel_letters or PanelLetters()).clone(sequence=sequence)
        ))
    if not changes.keys() & {*GRID, "width_in"}:
        return page
    for key in GRID:
        if values[key] is None:
            raise ValueError(
                f"Set the {_GRID_NAMES[key]} first: this change gives every panel the same size and gap")
    columns, gap = values["columns"], values["column_gap_in"] * 72.0
    width = (page.size.width_pt() - sum(page.margins_pt[:2]) - gap * (columns - 1)) / columns
    if width <= 0:
        raise ValueError("Page margins and column gaps leave no positive panel width")
    size = PhysicalSize(width, values["panel_height_in"] * 72.0, "pt")
    cells = [cell.clone(figure=cell.figure.clone(size=size)) for cell in cells]
    return page.clone(rows=[
        PageRow(gap_pt=gap, cells=cells[start:start + columns])
        for start in range(0, len(cells), columns)
    ])


def _defaults_reason(page: Page) -> str | None:
    for figure in figures_of(page):
        try:
            validate_style_figure(figure)
        except ValueError as exc:
            return f"Panel {figure.id!r} cannot follow page style defaults: {exc}"
    return None


def style_state(page: Figure | Page, root: Path) -> dict[str, object]:
    if not isinstance(page, Page):
        return {"available": False}
    panels = []
    for figure in figures_of(page):
        drawn = figure.clone(style=page.style | figure.style)
        reason = unavailable_reason(drawn)
        panels.append({
            "id": figure.id,
            "reason": reason,
            "values": {} if reason else panel_values(drawn),
            "overrides": sorted(figure.style),
        })
    fonts = font_state(page, root)
    return {
        "available": True,
        "reason": _defaults_reason(page),
        "values": style_values(page, figures_of(page)) | {"font": fonts["font"]},
        "overrides": sorted(page.style),
        "font_options": fonts["font_options"],
        "panels": panels,
    }


def apply_style(page: Figure | Page, root: Path, *, child_id: object, changes: object) -> Page:
    """Change the page's defaults, or one panel's own values.

    A panel stores only what was changed on it, so it keeps following the page otherwise.
    """
    if not isinstance(page, Page):
        raise ValueError("Page style editing requires a saved Page specification")
    if child_id is not None:
        if child_id not in [figure.id for figure in figures_of(page)]:
            raise ValueError(f"unknown page panel {child_id!r}")
        return _rewrite_page_children(
            page,
            lambda figure: apply_settings(figure, root, changes, PANEL_SETTINGS)
            if figure.id == child_id else figure,
        )
    changes = read_changes(changes, SIZES | {"font": Str()})
    style = edit_style(page.style, changes)
    reason = _defaults_reason(page) if style else None
    if reason:
        raise ValueError(reason)
    if "font" in changes:
        fonts = chosen_fonts(page, root, changes["font"])
        page = _rewrite_page_children(
            page.clone(fonts=fonts), lambda figure: figure.clone(fonts=fonts),
        )
    return page.clone(style=style)
