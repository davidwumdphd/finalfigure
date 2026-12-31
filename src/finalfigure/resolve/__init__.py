"""Figure in, positioned drawing out: the ``resolve()`` orchestrator and its dispatch.

Each pass runs through ``_run(stage, figure_id)``, which names the stage in the
``ResolveError`` it raises and keeps the cause.
"""

from dataclasses import replace
from functools import partial
from pathlib import Path

from finalfigure.checks import check
from finalfigure.font import audit_custom_text, face_refs, load_faces
from finalfigure.fonts import FaceSet
from finalfigure.geom import Document, Group
from finalfigure.layout import PanelRequest
from finalfigure.spec.nodes import Compose, FacetGrid, Figure, ImagePanel, Page, data_in_use
from finalfigure.theme import ResolvedTheme, resolve_theme
from finalfigure.resolve.style import apply_figure_style

from finalfigure.resolve.compose import _resolve_compose
from finalfigure.resolve.page import _resolve_page
from finalfigure.resolve.cartesian._annotations import _validate_text_annotations
from finalfigure.resolve.cartesian._checks import check_style
from finalfigure.resolve.cartesian._infer import is_reference_scatter
from finalfigure.resolve.cartesian._resolve import _resolve_cartesian
from finalfigure.resolve.facet import _resolve_auto_facet
from finalfigure.resolve.pipeline import (
    audit_page_ink,
    PanelTargetUnsupported,
    ResolveError,
    _p1_resolve_spec,
    _p2_build_table,
    _p2t_layer_tables,
    _run,
)
from finalfigure.resolve.picture import around, place_image
from finalfigure.resolve.scatter import _resolve_scatter

__all__ = ["resolve", "ResolveError"]


def _check_figure(fig: Figure) -> None:
    # A figure changed with clone() has not been checked since.
    fig.check()
    for layer in fig.layers:
        layer.check()


def _finish_document(
    doc: Document, fig: Figure, faces: FaceSet, panel: PanelRequest | None
) -> Document:
    # Every kind of figure ends here. A report still None means that nothing read the
    # request; the page row that made it catches this error and leaves the figure as it is.
    if panel is not None and panel.report is None:
        raise PanelTargetUnsupported(
            f"figure {fig.id!r} cannot align its plot frame to a target rect"
        )
    resolved = replace(doc, faces=face_refs(fig.fonts))
    _run("auditing custom font text", fig.id, audit_custom_text, resolved, faces)
    if fig.page_overflow != "clip":
        _run(
            "auditing page containment",
            fig.id,
            audit_page_ink,
            resolved,
            faces,
            "figure",
            "enlarge the page or adjust its layout. Use .page_overflow('clip') only for "
            "intentional bleed or faithful reproduction of a clipped source.",
        )
    if fig.checks:
        _run("checking the drawing", fig.id, partial(check, **fig.checks, faces=faces), resolved)
    return resolved


_AXIS_GUIDE_OPTIONS = ("label_gap", "title_gap", "label_size", "label_flush", "tick_length", "tick_width")


def _reject_unread_guide_options(fig: Figure) -> None:
    """Fail on a guide option this figure's resolver would not read. Only the generic
    cartesian path reads them all."""
    for g in fig.guides:
        names = (_AXIS_GUIDE_OPTIONS if g.kind == "axis"
                 else ("label_size", "title_size") if g.kind == "legend" else ())
        unread = [n for n in names if isinstance(getattr(g, n), (int, float))]
        if unread:
            raise ValueError(f"figure {fig.id!r}: this layout does not read the "
                             f"{g.kind} guide option(s) {', '.join(unread)}")


def resolve(
    fig: Figure | Compose | Page,
    *,
    root: Path,
    theme: ResolvedTheme | None = None,
    panel: PanelRequest | None = None,
) -> Document:
    # Internal, runtime-only: the public ff.resolve facade forwards no such
    # keyword, and no target ever reaches the wire.
    if panel is not None and not isinstance(fig, Figure):
        raise ValueError(
            "a target plot frame can only be requested for a Figure; "
            f"{type(fig).__name__} has no single panel"
        )
    if isinstance(fig, Compose):
        return _run("composing", fig.id, _resolve_compose, fig, root, theme)
    if isinstance(fig, Page):
        return _run("paginating", fig.id, _resolve_page, fig, root, theme)

    has_transforms = any(lyr.transforms for lyr in fig.layers)
    if has_transforms and isinstance(fig.layout, FacetGrid):
        raise ValueError(
            "facets do not support histograms, box plots, violins, fits or summaries; "
            "draw one figure for each group and put them on a page"
        )
    # An explicit theme overrides; otherwise resolve the figure's theme_ref through the
    # engine's theme registry.
    if theme is None:
        theme = resolve_theme(fig.theme_ref)
    fid = fig.id
    _run("checking the figure", fid, _check_figure, fig)
    fig, theme = _run("applying figure style", fid, apply_figure_style, fig, theme)
    if isinstance(fig.layout, ImagePanel):
        faces = _run("loading fonts", fid, load_faces, fig.fonts, root)
        plot, picture, writing = _run("placing the image", fid, place_image, fig, theme, faces, root)
        # Its marks are drawn as a plot of their own, which checks nothing twice.
        doc = Document(fig.size.width_pt(), fig.size.height_pt(), Group("root", "root"))
        if fig.layers:
            doc = resolve(plot.clone(checks={}, style={}), root=root, theme=theme)
        return _finish_document(around(doc, picture, writing), fig, faces, panel)
    for guide in fig.guides:
        if isinstance(guide.multiline_align, str):
            theme = replace(theme, y_label_first_line=guide.multiline_align == "first")
    _run("validating editable text", fid, _validate_text_annotations, fig)
    faces = _run("loading fonts", fid, load_faces, fig.fonts, root)
    if theme.title_weight != 400:
        theme = replace(theme, title_font=_run("loading fonts", fid, faces.at, theme.title_weight))

    # Called only for its error: a column the figure names but no plot can draw.
    _run("checking columns", fid, data_in_use, fig)
    table = _run("building tables", fid, _p2_build_table, fig, root)

    layer_tables = _run("building layer tables", fid, _p2t_layer_tables, fig, table)

    ir1 = _run("resolving spec + theme", fid, _p1_resolve_spec, fig, table, theme,
               layer_tables)

    for layer in ir1.layers:
        _run("checking mark styles", fid, check_style, layer)

    faceted = isinstance(fig.layout, FacetGrid)
    if faceted or is_reference_scatter(fig):
        _run("checking guide options", fid, _reject_unread_guide_options, fig)
    if faceted:
        doc = _run("resolving automatic facet", fid, _resolve_auto_facet, fig, ir1, table, faces)
    elif is_reference_scatter(fig):
        doc = _run("resolving scatter", fid, _resolve_scatter, fig, ir1, table, faces, root, panel)
    else:
        doc = _run("resolving cartesian", fid,
                   partial(_resolve_cartesian, panel_request=panel, resource_root=root), fig, ir1, table, faces)
    return _finish_document(doc, fig, faces, panel)
