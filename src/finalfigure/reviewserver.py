"""``finalfigure review``: edit one saved Figure or Page spec in the browser.

Every request draws the whole document again, so the resolver stays the only source of
geometry. The browser sends the setting or label position it wants. Nothing is written
until the edited document has been drawn and exported, and an edit made from an outdated
page is refused.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from html import escape
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from finalfigure import figureserver
from finalfigure._atomic import atomic_write, exclusive_path_lock
from finalfigure._errors import error_chain
from finalfigure._strict_json import finite_number, strict_json
from finalfigure.annotation_overrides import (
    AnnotationPosition,
    load_all_annotation_positions,
    reset_annotation_position,
    write_annotation_position,
)
from finalfigure.api import _fonts, with_positions
from finalfigure.export import Fonts
from finalfigure.export.pdf import render_pdf
from finalfigure.export.svg import render_svg
from finalfigure.figureserver import CONTENT_TYPES, Handler, RequestError, page_asset
from finalfigure.font import load_faces
from finalfigure.geom import Document, _glyph_runs
from finalfigure.resolve import resolve
from finalfigure.review_library import PanelLibrary, check_ownership, positions_file
from finalfigure.review_page import apply_layout, apply_style, layout_state, style_state
from finalfigure.review_settings import apply_settings, figures_of, settings_state
from finalfigure.spec.builder import ComposeBuilder, _rewrite_page_children, read_spec, script_copy, spec_bytes
from finalfigure.spec.nodes import Figure, Page

# Checked before a request is read.
MAX_REQUEST_BYTES = 16384

# Panel id (None for a figure on its own) -> annotation id -> label key -> saved position.
type _Positions = dict[str | None, dict[str, dict[str, AnnotationPosition]]]


@dataclass(frozen=True)
class _Spec:
    """The bytes of a spec file, and the document they hold."""

    data: bytes
    document: Figure | Page

    @classmethod
    def parse(cls, data: bytes) -> _Spec:
        builder = read_spec(data)
        if isinstance(builder, ComposeBuilder):
            raise ValueError("finalfigure review edits Figure or Page specs, and this is a composite spec")
        return cls(data, builder.spec())

    @property
    def revision(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


def _with_positions_file(document: Figure | Page, path: str | None, child_id: str | None = None) -> Figure | Page:
    """``document`` reading another positions file, for one panel or for all of them."""
    if isinstance(document, Figure):
        return document.clone(annotation_overrides=path)
    return _rewrite_page_children(
        document,
        lambda figure: figure.clone(annotation_overrides=path) if child_id in (None, figure.id) else figure,
    )


class ReviewSession:
    """One saved spec, the folder it is in, which keeps its label positions, and the root folder
    of its images and fonts."""

    def __init__(
        self, spec: str | Path, *, root: str | Path | None = None, library: str | Path | None = None,
    ) -> None:
        self.spec_path = Path(spec).absolute()
        self.home = self.spec_path.parent
        self.root = self.home if root is None else Path(root).absolute()
        self._library = None if library is None else PanelLibrary(library, root=self.root)
        # Serves the tabs of this session. The file locks below serve other processes.
        self._lock = threading.Lock()
        self._load()

    @property
    def figure(self) -> Figure | Page:
        return self._spec.document

    def _load(self) -> None:
        target = self.spec_path.resolve()
        spec = _Spec.parse(target.read_bytes())
        check_ownership(spec.document, self.home, self.root, target, self._library)
        self._positions(spec.document)
        try:
            self._resolve(spec.document)
        except Exception:
            # A saved position may be what cannot be drawn. The editor then opens without
            # a drawing, so that the position can be removed.
            self._resolve(_with_positions_file(spec.document, None))
        self._target, self._spec = target, spec

    def _is_current(self) -> bool:
        return self.spec_path.resolve() == self._target and self._target.read_bytes() == self._spec.data

    def _check_revision(self, revision: object) -> None:
        if revision != self._spec.revision or not self._is_current():
            raise RequestError(
                "The figure settings changed. Reload the editor before saving this edit.", status=409,
            )

    @contextmanager
    def _editing(self, revision: object) -> Iterator[None]:
        """Hold the spec against other tabs, editors and scripts, and refuse an outdated edit."""
        with self._lock, exclusive_path_lock(self._target):
            self._check_revision(revision)
            try:
                check_ownership(self.figure, self.home, self.root, self._target, self._library)
            except (OSError, ValueError) as exc:
                raise RequestError(f"The figure's files are unsafe to edit: {exc}") from exc
            yield

    # --- drawing -------------------------------------------------------------

    def _resolve(self, document: Figure | Page) -> Document:
        return resolve(with_positions(document, lambda _: self.home, self.root), root=self.root)

    def _fonts(self, document: Figure | Page, doc: Document) -> Fonts:
        return _fonts(doc, load_faces(document.fonts, self.root))

    def _pdf(self, document: Figure | Page, doc: Document) -> bytes:
        return render_pdf(doc, self._fonts(document, doc))

    def _positions_files(self, document: Figure | Page) -> dict[str | None, Path | None]:
        """Each panel's positions file by panel id. A figure on its own has the id None."""
        if isinstance(document, Figure):
            return {None: positions_file(document, self.home, self.root)}
        return {figure.id: positions_file(figure, self.home, self.root) for figure in figures_of(document)}

    def _positions(self, document: Figure | Page) -> _Positions:
        return {
            child_id: {} if path is None else load_all_annotation_positions(path)
            for child_id, path in self._positions_files(document).items()
        }

    def _draw(self, document: Figure | Page) -> tuple[Document, _Positions]:
        """The drawing, and the saved positions it was drawn with.

        Another editor can save a position in between. The page would then take the new one
        for what it shows, and moving that label would replace a position nobody saw.
        """
        while True:
            positions = self._positions(document)
            doc = self._resolve(document)
            if self._positions(document) == positions:
                return doc, positions

    def _view(self, spec: _Spec, doc: Document | None, positions: _Positions) -> dict[str, object]:
        """What the page shows for a document: its drawing, its labels, and its settings."""
        document = spec.document
        files = self._positions_files(document)
        items = []
        for run in () if doc is None else _glyph_runs(doc.root):
            if run.anchor_x is None:
                continue
            reason = None
            if run.annotation_id is None:
                reason = "the annotation declares no id, so no adjustment can address it"
            elif files[run.child_id] is None:
                reason = "the figure declares no annotation_overrides file to record adjustments in"
            items.append({
                "child_id": run.child_id,
                "annotation_id": run.annotation_id,
                "item_key": run.key,
                "anchor": {"x_pt": run.anchor_x, "y_pt": run.anchor_y},
                "offset": {"dx_pt": run.drag_dx, "dy_pt": run.drag_dy},
                "editable": reason is None,
                "saved": run.key in positions[run.child_id].get(run.annotation_id, {}),
                "read_only_reason": reason,
            })
        drawn = {(item["child_id"], item["annotation_id"], item["item_key"]) for item in items}
        return {
            "svg": "" if doc is None else render_svg(
                doc, self._fonts(document, doc), include_review_metadata=True),
            "state": {
                "revision": spec.revision,
                "shown": "" if doc is None else _drawing_id(doc),
                "items": items,
                # Every stored adjustment, including one that no label uses anymore.
                "adjustments": [
                    {
                        "child_id": child_id,
                        "annotation_id": annotation_id,
                        "item_key": key,
                        "offset": {"dx_pt": position.dx_pt, "dy_pt": position.dy_pt},
                        "resolved": (child_id, annotation_id, key) in drawn,
                    }
                    for child_id, annotations in positions.items()
                    for annotation_id, saved in sorted(annotations.items())
                    for key, position in sorted(saved.items())
                ],
                "settings": settings_state(document, self.root),
                "page_settings": layout_state(document),
                "page_style": style_state(document, self.root),
                "panel_library": (
                    self._library.state(document) if self._library and isinstance(document, Page) else None
                ),
            },
        }

    def _view_or_error(self, spec: _Spec) -> dict[str, object]:
        """The view, or one without a drawing that says why the document cannot be drawn."""
        try:
            drawn = self._draw(spec.document)
        except Exception as exc:
            view = self._view(spec, None, self._positions(spec.document))
            return {**view, "state": {**view["state"], "resolve_error": error_chain(exc)}}
        return self._view(spec, *drawn)

    def _refresh(self) -> None:
        if not self._is_current():
            self._load()

    def payload(self) -> dict[str, object]:
        with self._lock:
            self._refresh()
            return self._view_or_error(self._spec)

    def export(self, kind: str, shown: str = "") -> bytes:
        """The saved document as a file, without anything the editor adds. A page names the
        drawing it shows, and is refused another one."""
        with self._lock:
            self._refresh()
            doc = self._resolve(self.figure)
            if shown and shown != _drawing_id(doc):
                raise RequestError("The figure changed. Reload the editor to see it before downloading.", status=409)
            if kind == "pdf":
                return self._pdf(self.figure, doc)
            return render_svg(doc, self._fonts(self.figure, doc)).encode("utf-8")

    # --- edits to the spec ---------------------------------------------------

    def _edit(self, revision: object, change: Callable[[], Figure | Page]) -> dict[str, object]:
        with self._editing(revision):
            try:
                # Read back, because what is saved must load again.
                edited = _Spec.parse(spec_bytes(change()))
                check_ownership(edited.document, self.home, self.root, self._target, self._library)
                doc, positions = self._draw(edited.document)
                view = self._view(edited, doc, positions)
                self._pdf(edited.document, doc)
            except Exception as exc:
                raise RequestError(f"This change was not saved: {error_chain(exc)}") from exc
            # Someone may have saved the file from a text editor in the meantime.
            self._check_revision(revision)
            scripted = script_copy(self._target)
            if not scripted.exists():
                atomic_write(scripted, self._spec.data)
                shutil.copymode(self._target, scripted)
            atomic_write(self._target, edited.data)
            self._spec = edited
            return view

    def settings(self, *, revision: object, changes: object) -> dict[str, object]:
        return self._edit(revision, lambda: apply_settings(self.figure, self.root, changes))

    def page_settings(self, *, revision: object, changes: object) -> dict[str, object]:
        return self._edit(revision, lambda: apply_layout(self.figure, changes))

    def page_style(self, *, revision: object, child_id: object, changes: object) -> dict[str, object]:
        """Change the page's shared sizes and font, or one panel's own settings."""
        return self._edit(
            revision, lambda: apply_style(self.figure, self.root, child_id=child_id, changes=changes),
        )

    def page_panels(self, *, revision: object, action: object, panel_id: object) -> dict[str, object]:
        """Add a panel from the library to the page, or take one off it."""
        library = self._library
        if library is None:
            raise RequestError("No panel library is configured for this review session")
        return self._edit(
            revision, lambda: library.change(self.figure, action=action, panel_id=panel_id),
        )

    # --- edits to label positions --------------------------------------------

    def save(self, *, dx_pt: object, dy_pt: object, **label: object) -> dict[str, object]:
        """Put one label at an offset from its anchor."""
        try:
            position = AnnotationPosition(finite_number(dx_pt, "dx_pt"), finite_number(dy_pt, "dy_pt"))
        except ValueError as exc:
            raise RequestError(str(exc)) from None
        return self._move(position, **label)

    def reset(self, **label: object) -> dict[str, object]:
        """Return one label to automatic placement, even when the figure cannot be drawn."""
        return self._move(None, **label)

    def _positions_path(self, child_id: object) -> Path:
        """The file to save a label's position in."""
        files = self._positions_files(self.figure)
        if child_id not in list(files):
            raise RequestError(f"unknown page child {child_id!r}; this page contains {list(files)}")
        path = files[child_id]
        if path is None:
            raise RequestError(
                f"figure {child_id or self.figure.id!r} declares no annotation_overrides file "
                "to record adjustments in"
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def _move(
        self, position: AnnotationPosition | None, *, revision: object, child_id: object,
        annotation_id: object, item_key: object, expected_offset: object,
    ) -> dict[str, object]:
        """Change a private copy of the positions file, draw from it, then publish it."""
        for name, value in (("annotation_id", annotation_id), ("item_key", item_key)):
            if not isinstance(value, str) or not value:
                raise RequestError(f"{name} must be a non-empty string, got {value!r}")
        label = {"annotation_id": annotation_id, "item_key": item_key}
        with self._editing(revision):
            path = self._positions_path(child_id)
            # Another document may keep this figure's positions in the same file.
            with (
                exclusive_path_lock(path),
                tempfile.TemporaryDirectory(dir=path.parent, prefix=".finalfigure-review-") as folder,
            ):
                before = _read_if_present(path)
                saved = load_all_annotation_positions(path).get(annotation_id, {}).get(item_key)
                if expected_offset != (None if saved is None else asdict(saved)):
                    raise RequestError(
                        f"The position of {item_key!r} changed. Reload the editor before retrying.", status=409,
                    )
                draft = Path(folder, "positions.json")
                if before is not None:
                    draft.write_bytes(before)
                relative = draft.relative_to(self.home.resolve()).as_posix()
                trial = _Spec(self._spec.data, _with_positions_file(self.figure, relative, child_id))
                if position is None:
                    if not reset_annotation_position(draft, **label):
                        raise RequestError(f"{item_key!r} has no saved position to reset")
                    view = self._view_or_error(trial)
                else:
                    write_annotation_position(draft, **label, **asdict(position))
                    try:
                        view = self._view(trial, *self._draw(trial.document))
                    except Exception as exc:
                        raise RequestError(
                            f"The new position of {item_key!r} was not saved: {error_chain(exc)}"
                        ) from exc
                    _require_movable(view["state"]["items"], child_id, annotation_id, item_key)
                # Someone may have saved either file from a text editor in the meantime.
                self._check_revision(revision)
                if _read_if_present(path) != before:
                    raise RequestError(f"{path} changed. Reload the editor before retrying.", status=409)
                atomic_write(path, draft.read_bytes())
                return view


def _drawing_id(doc: Document) -> str:
    return hashlib.sha256(json.dumps(doc.to_json()).encode()).hexdigest()


def _read_if_present(path: Path) -> bytes | None:
    return path.read_bytes() if path.exists() else None


def _require_movable(items: list[dict], child_id: str | None, annotation_id: str, item_key: str) -> None:
    """Refuse to save a position for a label the figure does not draw, or cannot move."""
    labels = {(item["annotation_id"], item["item_key"]): item["read_only_reason"]
              for item in items if item["child_id"] == child_id}
    if labels.get((annotation_id, item_key), "missing") is not None:
        movable = [label for label, reason in labels.items() if reason is None]
        raise RequestError(
            f"no movable label {item_key!r} in annotation {annotation_id!r}; the figure has "
            f"{movable or sorted(set(labels.values()))}"
        )


def _page(session: ReviewSession) -> str:
    """The editor page. A document that cannot be opened still gets one, with the reason."""
    try:
        view = session.payload()
    except Exception as exc:  # noqa: BLE001 - reported in the page, not fatal
        view = {"error": error_chain(exc)}
    values = {
        "title": escape(session.figure.id),
        "css": page_asset("review.css"),
        "js": page_asset("review.js"),
        # Text from a figure must not end the script element it is in.
        "view": json.dumps(view, allow_nan=False).replace("<", "\\u003c"),
    }
    return re.sub(r"\{\{(\w+)\}\}", lambda match: values[match[1]], page_asset("review.html"))


# What the browser sends to each edit, exactly.
_LABEL = {"revision", "child_id", "annotation_id", "item_key", "expected_offset"}
_EDITS: dict[str, tuple[Callable[..., dict[str, object]], set[str]]] = {
    "/save": (ReviewSession.save, _LABEL | {"dx_pt", "dy_pt"}),
    "/reset": (ReviewSession.reset, _LABEL),
    "/settings": (ReviewSession.settings, {"revision", "changes"}),
    "/page-settings": (ReviewSession.page_settings, {"revision", "changes"}),
    "/page-style": (ReviewSession.page_style, {"revision", "child_id", "changes"}),
    "/page-panels": (ReviewSession.page_panels, {"revision", "action", "panel_id"}),
}


class _Handler(Handler):
    session: ReviewSession

    def _body(self) -> dict[str, object]:
        # Another site's page can post a form here, but not this content type.
        content_type = self.headers.get("Content-Type", "")
        if content_type.partition(";")[0].strip().casefold() != "application/json":
            raise RequestError(
                f"request Content-Type must be application/json, got {content_type!r}", status=415,
            )
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal():
            raise RequestError("request must declare Content-Length", status=411)
        if int(length) > MAX_REQUEST_BYTES:
            raise RequestError(f"request body exceeds {MAX_REQUEST_BYTES} bytes", status=413)
        try:
            body = strict_json(self.rfile.read(int(length)))
        except TimeoutError:
            raise RequestError("request body timed out", status=408) from None
        except ValueError as exc:
            raise RequestError(f"could not parse JSON body: {exc}") from None
        if not isinstance(body, dict):
            raise RequestError("request body must be a JSON object")
        return body

    def answer(self) -> tuple[bytes, dict[str, str]]:
        url = urlsplit(self.path)
        path = url.path
        if self.command == "POST":
            return self._edit(path)
        if path == "/":
            return _page(self.session).encode("utf-8"), {"Content-Type": "text/html; charset=utf-8"}
        if path in ("/export.pdf", "/export.svg"):
            kind = path[-3:]
            return self.session.export(kind, *parse_qs(url.query).get("shown", ())[:1]), {
                "Content-Type": CONTENT_TYPES[f".{kind}"],
                "Content-Disposition": f'attachment; filename="figure.{kind}"',
            }
        raise RequestError(f"unknown path {path!r}", status=404)

    def _edit(self, path: str) -> tuple[bytes, dict[str, str]]:
        if path not in _EDITS:
            raise RequestError(f"unknown path {path!r}", status=404)
        edit, fields = _EDITS[path]
        body = self._body()
        if body.keys() != fields:
            raise RequestError(f"{path} needs exactly {', '.join(sorted(fields))}; got {', '.join(sorted(body))}")
        view = edit(self.session, **body)
        return (
            json.dumps(view, allow_nan=False).encode("utf-8"),
            {"Content-Type": "application/json; charset=utf-8"},
        )

    do_POST = Handler.do_GET


def make_server(session: ReviewSession, *, port: int = 0) -> ThreadingHTTPServer:
    """Bind a server for one session without starting its loop.

    The editor writes files and has no password, so it answers only this machine.
    """
    return ThreadingHTTPServer(
        ("127.0.0.1", port), type("_BoundHandler", (_Handler,), {"session": session}),
    )


def serve(
    spec: str | Path, *, root: str | Path | None = None, library: str | Path | None = None, port: int = 8766,
) -> None:
    """Serve one saved spec for annotation review until interrupted."""
    session = ReviewSession(spec, root=root, library=library)
    figureserver.run(make_server(session, port=port), "review", f"{session.figure.id}, root={session.root}")


__all__ = ["MAX_REQUEST_BYTES", "ReviewSession", "make_server", "serve"]
