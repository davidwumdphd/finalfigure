"""High-level resolve and export helpers for standalone use.

This module is deliberately a thin facade over the typed spec, pure resolver, and
existing dumb exporters. It owns no layout or rendering decisions. Public integration
is handled by ``finalfigure.__init__`` and the fluent builder.
"""

from __future__ import annotations

from collections.abc import Callable
from html import escape
from pathlib import Path

from finalfigure._atomic import atomic_write
from finalfigure.export import Fonts, FontSource, print_size, runs_by_font
from finalfigure.export.pdf import render_pdf
from finalfigure.export.raster import render_png
from finalfigure.export.svg import render_svg
from finalfigure.font import load_faces
from finalfigure.fonts import FaceSet, inter_faces
from finalfigure.geom import Document
from finalfigure.resolve import resolve as _resolve
from finalfigure.spec.builder import ComposeBuilder, FigureBuilder, PageBuilder, _rewrite_page_children
from finalfigure.spec.coerce import coerce_data
from finalfigure.spec.data import materialize
from finalfigure.spec.datasource import InlineData, _resolve_under_root
from finalfigure.spec.nodes import Compose as ComposeSpec
from finalfigure.spec.nodes import Layer, Point, data_in_use, named_files, with_children
from finalfigure.spec.nodes import Figure as FigureSpec
from finalfigure.spec.nodes import Page as PageSpec
from finalfigure.spec.nodes import TransformSpec
from finalfigure.spec.transforms import run_transforms
from finalfigure.spec.validate import SpecValueError
from finalfigure.theme import ResolvedTheme

__all__ = ["resolve", "to_svg", "to_pdf", "to_png", "to_html", "savefig", "table"]


Builder = FigureBuilder | ComposeBuilder | PageBuilder
PlotSpec = FigureSpec | ComposeSpec | PageSpec
# A resolved Document, from resolve(), plate() or read_svg(), exports as it stands.
Drawable = Builder | PlotSpec | Document


# The fonts of one figure or page, or for a composite, each child's and the family name
# to export it under when two children give one name to different fonts.
_FaceSources = FaceSet | dict[str, tuple[FaceSet, str | None]]


def _as_spec(plot_or_spec: Builder | PlotSpec) -> PlotSpec:
    if isinstance(plot_or_spec, Builder):
        return plot_or_spec.spec()
    if isinstance(plot_or_spec, PlotSpec):
        return plot_or_spec
    raise TypeError(
        "plot_or_spec must be a finalfigure Figure builder or typed Figure spec, "
        "or a Compose builder or typed Compose spec, "
        "or a Page builder or typed Page spec, "
        f"got {type(plot_or_spec).__name__}"
    )


def _root_path(root: str | Path | None, plot: object = None) -> Path:
    """The folder a figure's files are in: ``root``, else beside the spec it was loaded from."""
    return Path((plot._root(root) if isinstance(plot, Builder) else root) or Path.cwd())


def positions_file(figure: FigureSpec, home: Path, root: Path) -> Path | None:
    """The file of a figure's moved labels, if it names one. It is in ``home``, the folder of the
    saved figure, and never in the ``root`` of its images and fonts, which other figures share."""
    name = figure.annotation_overrides
    if name is None:
        return None
    path = _resolve_under_root(home, name, label="Annotation overrides")
    for folder in (root, home.parent) if home != root and not path.exists() else ():
        if (folder / name).is_file():  # where an editor opened with --root used to keep them
            raise SpecValueError(f"{name} belongs beside the saved figure; move {folder / name} to {path}, "
                                 "or remove it if it is another figure's")
    return path


def with_positions(spec: PlotSpec, home: Callable[[FigureSpec], Path], root: Path) -> PlotSpec:
    """The same plot, where each figure names the file of its moved labels by its full path."""
    def find(figure: FigureSpec) -> FigureSpec:
        path = positions_file(figure, home(figure), root)
        return figure if path is None else figure.clone(annotation_overrides=str(path))

    if isinstance(spec, PageSpec):
        return _rewrite_page_children(spec, find)
    if isinstance(spec, ComposeSpec):
        return spec.clone(rows=[list(map(find, row)) for row in spec.rows])
    return find(spec)


def _located(plot: Drawable, root: str | Path | None) -> tuple[PlotSpec, Path]:
    """What to draw, and the folder its files are in. Labels moved in the browser are beside the
    figure that this script saved or loaded."""
    spec, folder = _as_spec(plot), _root_path(root, plot)
    homes, saved = getattr(plot, "_homes", {}), getattr(plot, "_saved", None)
    return with_positions(spec, lambda figure: homes.get(figure.id, saved or folder), folder), folder


def _composite_face_sets(comp: ComposeSpec, root: Path) -> dict[str, tuple[FaceSet, str | None]]:
    children = with_children(comp)[1:]
    loaded = [load_faces(child.fonts, root) for child in children]
    names = [_font_names(faces) for faces in (inter_faces(), *loaded)]  # Inter draws the letters
    out: dict[str, tuple[FaceSet, str | None]] = {}
    for index, (child, faces) in enumerate(zip(children, loaded)):
        own = names[index + 1]
        clash = any(own[name] != other[name] for other in names for name in own.keys() & other.keys())
        out[child.id] = faces, f"FinalFigureComposite{index}" if clash else None
    return out


def _font_names(faces: FaceSet) -> dict[object, bytes]:
    """The font file behind each name a drawing program could look one up by."""
    names: dict[object, bytes] = {}
    for weight in faces.weights():
        family = (faces.family or "Inter").casefold()
        names[family, weight] = names[faces.ps_name(weight)] = faces.at(weight)
    return names


def _fonts(doc: Document, faces: _FaceSources) -> Fonts:
    fonts: Fonts = {}
    for font_id, weight in runs_by_font(doc):
        source, alias = faces, None
        if isinstance(faces, dict):
            source, alias = (inter_faces(), None) if font_id == "label" else faces[font_id.partition("/")[0]]
        fonts[font_id, weight] = FontSource(
            source.at(weight),
            alias or source.family or "Inter",
            f"{alias}-{weight}" if alias else source.ps_name(weight),
        )
    return fonts


def resolve(
    plot_or_spec: Builder | PlotSpec,
    *,
    root: str | Path | None = None,
    theme: ResolvedTheme | None = None,
) -> Document:
    """Resolve a builder or typed spec into the positioned geometry IR."""
    spec, folder = _located(plot_or_spec, root)
    return _resolve(spec, root=folder, theme=theme)


def _resolve_assets(
    plot_or_spec: Drawable,
    root: str | Path | None,
    theme: ResolvedTheme | None,
) -> tuple[Document, _FaceSources]:
    if isinstance(plot_or_spec, Document):
        if theme is not None:
            raise ValueError("theme= has no effect on a drawing that is already resolved")
        if plot_or_spec.faces:
            raise ValueError("a resolved drawing with a custom font cannot be exported; export its figure")
        return plot_or_spec, inter_faces()
    spec, root_path = _located(plot_or_spec, root)
    doc = _resolve(spec, root=root_path, theme=theme)
    if isinstance(spec, ComposeSpec):
        return doc, _composite_face_sets(spec, root_path)
    return doc, load_faces(spec.fonts, root_path)


def _reject_scaling(plot_or_spec: Drawable, doc: Document, width_pt: float | None) -> None:
    if isinstance(plot_or_spec, Document) or print_size(doc, width_pt)[0] == doc.width_pt:
        return
    for spec in with_children(_as_spec(plot_or_spec)):
        checked = {} if isinstance(spec, ComposeSpec) else spec.checks
        if checked.get("type_sizes") or checked.get("image_dpi") and width_pt > doc.width_pt:
            raise ValueError(
                f"{spec.id!r} checks its {'type sizes' if checked.get('type_sizes') else 'image resolution'}, "
                f"and width_pt={width_pt:g} would print it at {width_pt / doc.width_pt:.3g} times the size; "
                "draw it at the width it prints at"
            )


def to_svg(
    plot_or_spec: Drawable,
    *,
    width_pt: float | None = None,
    root: str | Path | None = None,
    theme: ResolvedTheme | None = None,
) -> str:
    """Resolve a figure and return one self-contained SVG string."""
    doc, faces = _resolve_assets(plot_or_spec, root, theme)
    _reject_scaling(plot_or_spec, doc, width_pt)
    return render_svg(doc, _fonts(doc, faces), width_pt=width_pt)


def to_pdf(
    plot_or_spec: Drawable,
    *,
    width_pt: float | None = None,
    root: str | Path | None = None,
    theme: ResolvedTheme | None = None,
) -> bytes:
    """Resolve a figure and return deterministic PDF bytes."""
    doc, faces = _resolve_assets(plot_or_spec, root, theme)
    _reject_scaling(plot_or_spec, doc, width_pt)
    return render_pdf(doc, _fonts(doc, faces), width_pt=width_pt)


def to_png(
    plot_or_spec: Drawable,
    *,
    root: str | Path | None = None,
    theme: ResolvedTheme | None = None,
    dpi: float = 144.0,
) -> bytes:
    """Resolve a figure and return deterministic PNG bytes at ``dpi``."""
    doc, faces = _resolve_assets(plot_or_spec, root, theme)
    return render_png(doc, _fonts(doc, faces), dpi=dpi)


def to_html(
    plot_or_spec: Drawable,
    *,
    root: str | Path | None = None,
    theme: ResolvedTheme | None = None,
) -> str:
    """Resolve a figure and return one self-contained, server-free HTML document."""
    svg = to_svg(plot_or_spec, root=root, theme=theme)
    title = escape(plot_or_spec.root.id if isinstance(plot_or_spec, Document) else _as_spec(plot_or_spec).id)
    return (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f"<title>{title}</title>\n"
        "<style>html,body{margin:0;padding:0}body{display:flex;"
        "min-height:100vh;align-items:flex-start;justify-content:flex-start}"
        "svg{display:block;flex:none}</style>\n"
        "</head>\n"
        f"<body>{svg}</body>\n"
        "</html>\n"
    )


def _resource_paths(spec: PlotSpec, root: Path) -> tuple[Path, ...]:
    """Every file a plot from ``_located`` reads."""
    return tuple(Path(path) if label == "Annotation overrides" else _resolve_under_root(root, path, label=label)
                 for part in with_children(spec) for label, path in named_files(part))


def _validate_destination(output: Path, *inputs: Path) -> None:
    if not output.parent.exists():
        raise FileNotFoundError(
            f"output directory does not exist: {output.parent}"
        )
    if not output.parent.is_dir():
        raise ValueError(
            f"output parent must be a directory, got {output.parent}"
        )
    if output.is_symlink():
        raise ValueError(f"output path must not be a symlink: {output}")
    if output.exists() and not output.is_file():
        raise ValueError(f"output path must name a file, got {output}")
    for protected in inputs:
        try:
            alias = output.samefile(protected)
        except FileNotFoundError:
            alias = output.resolve() == protected.resolve()
        if alias:
            raise ValueError(
                f"output path {output} must not overwrite the spec or "
                f"a referenced resource ({protected})"
            )


def _render_payload(
    plot_or_spec: Drawable,
    output: Path,
    *,
    root: str | Path | None,
    dpi: float | None = None,
    theme: ResolvedTheme | None = None,
    dpi_name: str = "dpi",
) -> bytes:
    suffix = output.suffix.lower()
    if suffix != ".png" and dpi is not None:
        raise ValueError(f"{dpi_name} is only supported for .png output")
    if suffix == ".svg":
        return to_svg(plot_or_spec, root=root, theme=theme).encode()
    if suffix == ".pdf":
        return to_pdf(plot_or_spec, root=root, theme=theme)
    if suffix == ".png":
        return to_png(
            plot_or_spec, root=root, theme=theme, dpi=144.0 if dpi is None else dpi
        )
    if suffix == ".html":
        return to_html(plot_or_spec, root=root, theme=theme).encode()
    raise ValueError(
        f"unsupported output suffix {suffix or '<none>'!r} for {output}; "
        "expected .svg, .pdf, .png, or .html"
    )


def savefig(
    plot_or_spec: Drawable,
    path: str | Path,
    *,
    root: str | Path | None = None,
    theme: ResolvedTheme | None = None,
    dpi: float | None = None,
) -> Path:
    """Resolve and write SVG, PDF, PNG, or HTML based on ``path`` suffix."""
    output = Path(path)
    _validate_destination(output, *(
        () if isinstance(plot_or_spec, Document) else _resource_paths(*_located(plot_or_spec, root))))
    payload = _render_payload(plot_or_spec, output, root=root, dpi=dpi, theme=theme)
    atomic_write(output, payload)
    return output


def table(data: object, *transforms: TransformSpec, root: str | Path | None = None) -> dict[str, list]:
    """The numbers behind a layer, as columns: ``ff.table(data, ff.summary("value", "arm"))``."""
    source = coerce_data(data)
    if source is None:
        raise TypeError("table() needs data")
    if transforms:  # says what is wrong with a column they read
        source = data_in_use(FigureSpec(id="table", data=source, layers=[
            Layer(mark=Point(), channels={}, transforms=list(transforms))]))
    elif isinstance(source, InlineData) and source.unusable:  # every column is asked for
        raise SpecValueError(next(iter(source.unusable.values())))
    result = run_transforms(materialize(source, _root_path(root)), transforms)
    return {column.name: list(column.values) for column in result.columns}
