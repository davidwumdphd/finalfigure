"""Resolve a page: figures at the sizes and places the author set, plots aligned by row."""

import itertools
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from finalfigure import guides
from finalfigure.checks import check
from finalfigure.font import audit_custom_text, face_refs, load_faces
from finalfigure.fonts import FaceSet
from finalfigure.geom import RGB, Document, Group, Path as IRPath, Pos, Stroke
from finalfigure.layout import (
    PanelReport,
    PanelRequest,
    PanelTarget,
    Rect,
    _available_insets,
    _constrained_sides,
)
from finalfigure.resolve.assembly import Assembly
from finalfigure.resolve.pipeline import PanelTargetUnsupported, ResolveError, audit_page_ink
from finalfigure.spec.builder import _rewrite_page_children
from finalfigure.spec.nodes import Page, PageCell, PanelLetters
from finalfigure.spec.properties import UNSET
from finalfigure.spec.validate import SpecValueError
from finalfigure.text import font_metrics, measure_pt
from finalfigure.theme import ResolvedTheme, hex_rgb, resolve_theme

# Rounding slack for sizes converted from millimetres or inches.
_TOL_PT = 1e-9

# A slightly smaller panel can need a wider label band, so rounds need not settle.
_ALIGN_MAX_ROUNDS = 10

# How far a frame stands off its panels, where the page margins allow it.
_FRAME_PAD_PT = 6.0


@dataclass(frozen=True, slots=True)
class _Slot:
    """One figure's place on the page."""

    row_index: int
    cell_index: int
    cell: PageCell
    x: float
    y: float
    label_y: float


def _letter_band(letters: PanelLetters | None, faces: FaceSet) -> tuple[float, float]:
    """The height kept above each row for its letters, and their baseline in it."""
    if letters is None:
        return (0.0, 0.0)
    metrics = font_metrics(faces.at(letters.weight))
    line_h = (metrics.typo_ascender - metrics.typo_descender) * letters.size_pt / metrics.upem
    # A custom font can say this, and rows would then overlap unnoticed.
    if line_h < 0.0:
        raise ValueError(
            f"the page font has an inverted line box (typo ascender {metrics.typo_ascender!r}, "
            f"typo descender {metrics.typo_descender!r}); the panel-letter band cannot be negative"
        )
    return (line_h + letters.gap_pt, metrics.typo_ascender * letters.size_pt / metrics.upem)


def _overflow(required: float, available: float, dimension: str) -> str:
    need, room = f"{required:g}", f"{available:g}"
    if need == room:
        need, room = str(required), str(available)
    return f"needs {need}pt of {dimension} but the page has {room}pt between its margins"


def _plan(page: Page, band: float, ascender: float) -> tuple[_Slot, ...]:
    """Every figure's slot in reading order. Checked before any figure is resolved."""
    left, right, top, bottom = page.margins_pt
    inner_w = page.size.width_pt() - left - right
    inner_h = page.size.height_pt() - top - bottom
    widths = [[cell.figure.size.width_pt() for cell in row.cells] for row in page.rows]
    heights = [max(cell.figure.size.height_pt() for cell in row.cells) for row in page.rows]
    for index, (row, row_widths) in enumerate(zip(page.rows, widths, strict=True)):
        required = sum(row_widths) + (len(row_widths) - 1) * row.gap_pt
        if required > inner_w + _TOL_PT:
            raise ValueError(f"page row {index} {_overflow(required, inner_w, 'width')}")
    rows = len(heights)
    required = sum(heights) + rows * band + (rows - 1) * page.row_gap_pt
    if required > inner_h + _TOL_PT:
        raise ValueError(
            f"page content {_overflow(required, inner_h, 'height')}. "
            f"Row heights are {', '.join(f'{h:g}pt' for h in heights)}. "
            f"The panel-letter band adds {band:.4g}pt per row."
        )

    slots: list[_Slot] = []
    for row_index, (row, row_widths) in enumerate(zip(page.rows, widths, strict=True)):
        row_top = top + sum(heights[:row_index]) + row_index * (band + page.row_gap_pt)
        for cell_index, cell in enumerate(row.cells):
            slots.append(_Slot(
                row_index=row_index,
                cell_index=cell_index,
                cell=cell,
                x=left + sum(row_widths[:cell_index]) + cell_index * row.gap_pt,
                y=row_top + band,
                label_y=row_top + ascender,
            ))
    return tuple(slots)


def _panel_label(letters: PanelLetters, cell: PageCell, position: int) -> str | None:
    """The letter and title for one cell, or None when it has neither. An author's own label is
    used as written, without the prefix and suffix."""
    if cell.panel_label is not UNSET:
        letter = cell.panel_label
    elif letters.sequence == "decimal":
        letter = f"{letters.prefix}{position + 1}{letters.suffix}"
    else:
        value = chr(ord("a" if letters.sequence == "lower" else "A") + position)
        letter = f"{letters.prefix}{value}{letters.suffix}"
    return "  ".join(filter(None, (letter, cell.title))) or None


def _plan_labels(
    letters: PanelLetters | None, slots: tuple[_Slot, ...], faces: FaceSet
) -> tuple[str | None, ...]:
    """Every slot's letter. One wider than its cell would overprint the next cell, which
    no page-edge check can see."""
    if letters is None:
        return (None,) * len(slots)
    font = faces.at(letters.weight)
    labels = tuple(_panel_label(letters, slot.cell, i) for i, slot in enumerate(slots))
    for text, slot in zip(labels, slots, strict=True):
        advance = 0.0 if text is None else measure_pt(font, text, letters.size_pt)
        width = slot.cell.figure.size.width_pt()
        if advance > width + _TOL_PT:
            raise ValueError(
                f"page panel label {text!r} at cell [{slot.row_index},{slot.cell_index}] "
                f"(figure {slot.cell.figure.id!r}) is {advance!r}pt wide, "
                f"exceeding its {width!r}pt cell"
            )
    return labels


def _page_lines(page: Page, slots: Sequence[_Slot], band: float, color: RGB) -> Group:
    """A frame around the panels and lines between them, halfway across each gap."""
    width = 0.75
    pad = [min(margin, _FRAME_PAD_PT) - width / 2.0 for margin in page.margins_pt]
    rows = [[slot for slot in slots if slot.row_index == i] for i in range(len(page.rows))]
    ends = [[(s.x, s.x + s.cell.figure.size.width_pt(), s.y - band, s.y + s.cell.figure.size.height_pt())
             for s in row] for row in rows]
    left = min(x for row in ends for x, *_ in row) - pad[0]
    right = max(x for row in ends for _, x, *_ in row) + pad[1]
    tops = [row[0][2] for row in ends]
    bottoms = [max(y for *_, y in row) for row in ends]
    ys = [tops[0] - pad[2], *((a + b) / 2.0 for a, b in zip(bottoms, tops[1:])), bottoms[-1] + pad[3]]
    stroke = Stroke(color, width)
    paths = [IRPath(("M", "L", "L", "L", "Z"), (left, ys[0], right, ys[0], right, ys[-1], left, ys[-1]), stroke=stroke)]
    paths += [guides._hrule(left, right, y, stroke) for y in ys[1:-1]]
    paths += [guides._vrule((a[1] + b[0]) / 2.0, y0, y1, stroke)
              for row, y0, y1 in zip(ends, ys, ys[1:]) for a, b in itertools.pairwise(row)]
    return Group("axis", "page-lines", tuple((Pos(0.0, 0.0), path) for path in paths))


def _resolve_child(
    slot: _Slot, root: Path, theme: ResolvedTheme | None, request: PanelRequest | None = None,
) -> Document:
    from finalfigure.resolve import resolve  # noqa: PLC0415

    child = slot.cell.figure
    try:
        return resolve(child, root=root, theme=theme, panel=request)
    except PanelTargetUnsupported:
        raise  # _align_row leaves this figure where it is
    except Exception as cause:  # noqa: BLE001 - say which cell
        note = "" if request is None else " (its plot lines up with others in its row)"
        raise ResolveError(
            f"resolving page child [{slot.row_index},{slot.cell_index}]{note}", child.id
        ) from cause


def _resolve_child_aligned(
    slot: _Slot, root: Path, theme: ResolvedTheme | None, target: PanelTarget,
) -> tuple[Document, PanelReport]:
    request = PanelRequest(target)
    doc = _resolve_child(slot, root, theme, request)
    assert request.report is not None  # else PanelTargetUnsupported
    return doc, request.report


def _shared_axes(
    slots: Sequence[_Slot], test: Callable[[Iterable[bool]], bool]
) -> tuple[bool, bool]:
    """Whether ``test`` (any, all) holds for equal widths, and for equal heights, over
    every pair of figures."""
    pairs = list(itertools.combinations([slot.cell.figure.size for slot in slots], 2))
    return (
        bool(pairs) and test(abs(a.width_pt() - b.width_pt()) <= _TOL_PT for a, b in pairs),
        bool(pairs) and test(abs(a.height_pt() - b.height_pt()) <= _TOL_PT for a, b in pairs),
    )


def _align_row(
    row: tuple[_Slot, ...], root: Path, theme: ResolvedTheme | None
) -> dict[int, Document]:
    """The figures of one row whose plots line up, by cell index.

    Figures of one width share their plot's left and right edges, and figures of one
    height its top and bottom. Each figure first reports the room its own axes and legend
    need. The plots then get the largest shared extent that leaves room for all of them,
    and that repeats until every figure can use it. A figure that cannot place its plot on
    request, such as a facet grid, stays as it is and does not count.
    """
    align_x, align_y = _shared_axes(row, any)
    if not (align_x or align_y):
        return {}
    # Nothing fits a plot as large as the figure, so each one reports its natural layout.
    size = row[0].cell.figure.size
    target = PanelTarget(
        x=(0.0, size.width_pt()) if align_x else None,
        y=(0.0, size.height_pt()) if align_y else None,
    )
    slots: list[_Slot] = []
    reports: list[PanelReport] = []
    for slot in row:
        try:
            reports.append(_resolve_child_aligned(slot, root, theme, target)[1])
        except PanelTargetUnsupported:
            continue
        slots.append(slot)
    shared_x, shared_y = _shared_axes(slots, all)
    align_x, align_y = align_x and shared_x, align_y and shared_y
    if not (align_x or align_y):
        return {}

    # The same for every figure on the axes being aligned.
    usable = reports[0].usable
    seen: list[PanelTarget] = []
    while True:
        left, right, top, bottom = (
            max(getattr(report.required, side) for report in reports)
            for side in ("left", "right", "top", "bottom")
        )
        w, h = usable.w - left - right, usable.h - top - bottom
        if (align_x and w <= 0.0) or (align_y and h <= 0.0):
            raise _alignment_error(slots, target, reports, "their axes and legends leave no room")
        target = PanelTarget(
            x=(usable.x + left, w) if align_x else None,
            y=(usable.y + top, h) if align_y else None,
        )
        if target in seen or len(seen) == _ALIGN_MAX_ROUNDS:
            raise _alignment_error(slots, seen[-1], reports, "no shared size suits them all")
        seen.append(target)
        resolved = [_resolve_child_aligned(slot, root, theme, target) for slot in slots]
        reports = [report for _doc, report in resolved]
        if all(report.honored for report in reports):
            return {slot.cell_index: doc for slot, (doc, _) in zip(slots, resolved, strict=True)}


def _alignment_error(
    slots: Sequence[_Slot], target: PanelTarget, reports: Sequence[PanelReport], reason: str
) -> ValueError:
    lines = [f"page row {slots[0].row_index} cannot line up its plots: {reason}."]
    for slot, report in zip(slots, reports, strict=True):
        x, w = target.x or (report.usable.x, report.usable.w)
        y, h = target.y or (report.usable.y, report.usable.h)
        available = _available_insets(report.usable, Rect(x, y, w, h))
        short = {
            side: getattr(report.required, side) - getattr(available, side)
            for side in _constrained_sides(target)
        }
        needs = ", ".join(f"{pt:.3f}pt more on the {side}" for side, pt in short.items()
                          if pt > _TOL_PT)
        if needs:
            lines.append(f"  figure {slot.cell.figure.id!r} needs {needs}")
        elif not report.honored:
            lines.append(f"  figure {slot.cell.figure.id!r} has a frame(...) that does not match")
    lines.append(
        "Give the row's figures the same legend, axis titles and tick label angle, or the "
        "same frame(...); make them larger; or move one to a row of its own."
    )
    return ValueError("\n".join(lines))


def _resolve_page(page: Page, root: Path, theme: ResolvedTheme | None) -> Document:
    if not page.rows:
        raise SpecValueError("a page needs at least one row")
    page.check()
    if page.style:
        page = _rewrite_page_children(
            page, lambda child: child.clone(style={**page.style, **child.style}),
        )
    faces = load_faces(page.fonts, root)
    # A saved page spells an unset value as null.
    letters = None if page.panel_letters is UNSET else page.panel_letters
    band, ascender = _letter_band(letters, faces)
    slots = _plan(page, band, ascender)
    labels = _plan_labels(letters, slots, faces)

    assembly = Assembly()
    line_color = (theme or resolve_theme(page.theme_ref)).page_lines
    if line_color:
        assembly.panels.append((Pos(0.0, 0.0), _page_lines(page, slots, band, line_color)))
    texts = iter(labels)
    for _, group in itertools.groupby(slots, key=lambda slot: slot.row_index):
        row = tuple(group)
        aligned = _align_row(row, root, theme)
        for slot in row:
            name = slot.cell.figure.id
            doc = aligned.get(slot.cell_index) or _resolve_child(slot, root, theme)
            assembly.add_panel(name, doc, slot.x, slot.y)
            text = next(texts)
            if letters is not None and text is not None:
                # A figure's own font ids all contain "/", so this one is free.
                assembly.add_letter(
                    name, text, slot.x, slot.label_y, font=faces.at(letters.weight),
                    font_id="page-label", size=letters.size_pt, color=hex_rgb(letters.color),
                    weight=letters.weight,
                )
    doc = assembly.document(
        page.size.width_pt(), page.size.height_pt(), faces=face_refs(page.fonts),
    )
    # The letters are the only text here that no figure has checked.
    audit_custom_text(doc, faces)
    audit_page_ink(
        doc, faces, "page", "enlarge the page, reduce its margins, or shrink a child",
    )
    if page.checks:
        check(doc, **page.checks, faces=faces)
    return doc
