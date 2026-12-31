"""Saved figures that can be added to a page, and the files the editor must not write."""

from __future__ import annotations

import stat
from dataclasses import dataclass
from pathlib import Path

from finalfigure._strict_json import strict_json
from finalfigure.api import _resource_paths, positions_file
from finalfigure.review_page import GRID, apply_layout, layout_values
from finalfigure.review_settings import figures_of
from finalfigure.spec.builder import FigureBuilder, read_spec, script_copy
from finalfigure.spec.datasource import _resolve_under_root
from finalfigure.spec.nodes import Figure, Page, PageCell, PageRow, check_label_files
from finalfigure.spec.properties import Int, List, Property, Str, read_fields

_MANIFEST = {"version": Int(ge=1, le=1), "panels": List(Property())}
_ENTRY = {"spec": Str(), "title": Str(r".*\S.*", "text")}


def _same_file(left: Path, right: Path) -> bool:
    # A file system may ignore case, which shows only once both files exist.
    return str(left).casefold() == str(right).casefold() or (
        left.exists() and right.exists() and left.samefile(right)
    )


def _regular_bytes(path: Path, label: str) -> bytes:
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError(f"{label} must be a regular file")
    return path.read_bytes()


def check_ownership(
    document: Figure | Page, home: Path, root: Path, reviewed_spec: Path, library: PanelLibrary | None = None,
) -> None:
    """Saved positions must not share a file with a source, a font, data or another figure."""
    figures = [(figure, home) for figure in figures_of(document)]
    # The editor keeps the script's version of the spec next to it.
    protected = [reviewed_spec, script_copy(reviewed_spec)]
    if library is not None:
        figures += ((panel.figure, panel.path.parent) for panel in library.panels.values())
        protected += [library.target, *(panel.path for panel in library.panels.values())]
    for figure, _ in figures:
        protected += _resource_paths(figure.clone(annotation_overrides=None), root)
    check_label_files(((), figure) for figure, _ in figures)  # any of them can be put on the page
    owners: list[tuple[str, Path]] = []
    for figure, folder in figures:
        path = positions_file(figure, folder, root)
        if path is None:
            continue
        if path.exists() and not path.is_file():
            raise ValueError(f"annotation overrides for {figure.id!r} must name a regular file, got {path}")
        if any(_same_file(path, other) for other in protected):
            raise ValueError(
                f"annotation overrides for {figure.id!r} must not alias the reviewed spec, "
                f"its script copy, a panel source, data, a font or an older label file: {path}"
            )
        for owner, other in owners:
            # A page's panel and its own source in the library may share one file.
            if owner != figure.id and _same_file(path, other):
                raise ValueError(
                    f"annotation overrides for {owner!r} and {figure.id!r} alias the same file {path}"
                )
        owners.append((figure.id, path))


@dataclass(frozen=True)
class LibraryPanel:
    figure: Figure
    title: str
    spec: str
    path: Path
    data: bytes


class PanelLibrary:
    """The figures a manifest names, as they were when the editor started."""

    def __init__(self, manifest: str | Path, *, root: Path) -> None:
        self.root = root
        self.manifest = Path(manifest).absolute()
        self.target = self.manifest.resolve()
        self.data = _regular_bytes(self.target, "Panel library")
        self.panels: dict[str, LibraryPanel] = {}
        self.removed: dict[str, PageCell] = {}  # panels taken off the page, with their changes
        entries = read_fields(_MANIFEST, strict_json(self.data), ())["panels"]
        for index, entry in enumerate(entries):
            entry = read_fields(_ENTRY, entry, ("panels", index))
            path = _resolve_under_root(root, entry["spec"], label="Panel source spec")
            if any(_same_file(path, panel.path) for panel in self.panels.values()):
                raise ValueError("Panel library source specs must be distinct files")
            data = _regular_bytes(path, "Panel source spec")
            source = read_spec(data)
            if not isinstance(source, FigureBuilder):
                raise ValueError("Panel library sources must be saved Figure specs, not Page or Compose specs")
            figure = source.spec()
            if figure.id in self.panels:
                raise ValueError(f"Panel library has duplicate figure id {figure.id!r}")
            self.panels[figure.id] = LibraryPanel(figure, entry["title"], entry["spec"], path, data)

    def _check_unchanged(self) -> None:
        if self.manifest.resolve() != self.target or _regular_bytes(self.target, "Panel library") != self.data:
            raise ValueError("Panel library changed; restart review to load the new library")
        for panel in self.panels.values():
            path = _resolve_under_root(self.root, panel.spec, label="Panel source spec")
            if path != panel.path or _regular_bytes(path, "Panel source spec") != panel.data:
                raise ValueError(f"Panel source {panel.figure.id!r} changed; restart review to load it")

    def state(self, page: Page) -> dict[str, object]:
        ids = [figure.id for figure in figures_of(page)]
        reason = None
        try:
            self._check_unchanged()
        except (OSError, ValueError):
            reason = "The panel library or a source changed or is missing. Restart review to reload it."
        return {
            "available": reason is None,
            "reason": reason,
            "panels": [{"id": name, "title": panel.title, "in_page": name in ids}
                       for name, panel in self.panels.items()],
        }

    def change(self, page: Figure | Page, *, action: object, panel_id: object) -> Page:
        self._check_unchanged()
        if not isinstance(page, Page):
            raise ValueError("Adding or removing panels requires a Page")
        if panel_id not in list(self.panels):
            raise ValueError(f"Add the figure {panel_id!r} to the panel library before adding or removing it")
        cells = [cell for row in page.rows for cell in row.cells]
        others = [cell for cell in cells if cell.figure.id != panel_id]
        in_page = len(others) < len(cells)
        if action == "add":
            if in_page:
                raise ValueError(f"Panel {panel_id!r} is already in this page")
            cell = self.removed.get(panel_id) or PageCell(figure=self.panels[panel_id].figure)
            others.append(cell.clone(figure=cell.figure.clone(theme_ref=page.theme_ref, fonts=page.fonts)))
        elif action != "remove":
            raise ValueError("action must be add or remove")
        elif not in_page:
            raise ValueError(f"Panel {panel_id!r} is not in this page")
        elif not others:
            raise ValueError("The final panel cannot be removed; a Page must contain at least one panel")
        else:
            self.removed[panel_id] = next(cell for cell in cells if cell.figure.id == panel_id)
        values = layout_values(page)
        grid = {key: values[key] for key in GRID}
        if _panel_widths(apply_layout(page, grid)) != _panel_widths(page):
            raise ValueError("Choose a common equal-width page grid before changing panels")
        return apply_layout(page.clone(rows=[PageRow(cells=others)]), grid)


def _panel_widths(page: Page) -> list[list[float]]:
    return [[round(cell.figure.size.width_pt(), 6) for cell in row.cells] for row in page.rows]
