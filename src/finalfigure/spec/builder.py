"""Builders that make a figure, a composite or a page one step at a time.

Every step returns a new builder, so any of them can be kept and branched from.
"""

import copy
import hashlib
import json
import math
from collections.abc import Callable, Iterable, Sequence
from numbers import Real
from pathlib import Path
from typing import TYPE_CHECKING, Self

from finalfigure._atomic import atomic_write, exclusive_path_lock
from finalfigure._strict_json import strict_json
from finalfigure.spec.coerce import coerce_data
from finalfigure.spec.datasource import resource_under_root
from finalfigure.spec.nodes import (
    DEFAULT_BAR_RADIUS_PT,
    PT_PER_UNIT,
    Annotation,
    Compose,
    DeclaredPanel,
    FacetGrid,
    Figure,
    FontFace,
    Guide,
    ImagePanel,
    Layer,
    LayoutSpec,
    LinearScale,
    Mark,
    Page,
    PageCell,
    PageRow,
    PanelLetters,
    PhysicalSize,
    RiskTable,
    ScaleSpec,
    TransformSpec,
    area,
    check_font_faces,
    check_label_files,
    facet_grid,
    from_json,
    is_folder_name,
    named_files,
    line,
    linear,
    log,
    point,
    rect_xy,
    segment,
    with_children,
)
from finalfigure.spec.nodes import bin as bin_transform
from finalfigure.spec.nodes import box_stats as box_stats_transform
from finalfigure.spec.nodes import density as density_transform
from finalfigure.spec.nodes import dose_response as dose_response_transform
from finalfigure.spec.nodes import regress as regress_transform
from finalfigure.spec.nodes import sina as sina_transform
from finalfigure.spec.nodes import survival as survival_transform
from finalfigure.spec.validate import SpecValueError, check_names

if TYPE_CHECKING:
    from finalfigure.geom import Document
    from finalfigure.profiles import StyleProfile
    from finalfigure.theme import ResolvedTheme


def spec_bytes(doc: Figure | Compose | Page) -> bytes:
    """The contents of a saved file. The editor writes the same bytes, so an edit that was
    undone leaves the file as the script saved it."""
    return json.dumps(doc.to_wire(), sort_keys=True, indent=2, allow_nan=False).encode()


def _save_spec_payload(
    doc: Figure | Compose | Page,
    directory: str | Path,
    *,
    overwrite: bool = False,
    source: Path | None = None,
) -> Path:
    if not is_folder_name(doc.id):
        raise ValueError(f"figure id must be a single non-empty relative path component, got {doc.id!r}")
    if isinstance(doc, Page) and not doc.rows:
        raise SpecValueError("a page needs at least one row before it can be saved")
    root = Path(directory)
    if root.suffix == ".json":
        raise ValueError(
            f"save_spec() takes a folder and writes <folder>/{doc.id}/spec.json; got {root}"
        )
    root.mkdir(parents=True, exist_ok=True)
    root = root.resolve()
    out_dir = root / doc.id
    if out_dir.is_symlink():
        raise ValueError(
            f"figure output directory must not be a symlink: {out_dir}"
        )
    out_dir.mkdir(exist_ok=True)
    if out_dir.resolve() != out_dir:
        raise ValueError(
            f"figure output directory must stay within {root}: {out_dir}"
        )
    # The editor writes through a link, and keeps the script's copy beside the real file.
    link = out_dir / "spec.json"
    path = link.resolve()
    data = spec_bytes(doc)
    read_spec(data)  # what is written must load again
    scripted = script_copy(path)
    if not path.exists() and not scripted.exists():  # nothing the editor could have open
        atomic_write(path, data)
        return link
    if link.is_symlink() and path.exists() and not overwrite:
        try:
            read_spec(path.read_bytes())
        except ValueError:
            raise ValueError(f"{link} links to {path}, which is not a saved figure; remove the link, or "
                             "replace that file with overwrite=True") from None
    with exclusive_path_lock(path):
        # An edit may land while this waits for the lock, so look only once it is held.
        edited = path.exists() and scripted.exists() and not _same_json(path, scripted)
        if edited and not overwrite:
            if data == path.read_bytes():
                return link
            raise ValueError(
                f"{path} has changes saved in the browser editor that this would replace. "
                "To keep them, make the same changes in this script, then save with overwrite=True. Or have the "
                f"script start from ff.{type(doc).__name__}Builder.load(...) of that file, with the data it was "
                "saved with. To discard them, save with overwrite=True"
            )
        atomic_write(path, data)
        if source != path.parent:  # a figure loaded from here keeps the edits, which its first script would replace
            scripted.unlink(missing_ok=True)
    return link


def _same_json(first: Path, second: Path) -> bool:
    """Whether two files hold the same settings. Older versions spaced them differently."""
    a, b = first.read_bytes(), second.read_bytes()
    try:
        return a == b or json.loads(a) == json.loads(b)
    except ValueError:
        return False


def script_copy(spec_path: Path) -> Path:
    """Where the browser editor keeps the spec a script last saved, so that rerunning
    the script can tell whether it would discard edits."""
    return spec_path.with_suffix(".script.json")


class _Exportable:
    _doc: Figure | Compose | Page
    _holds: tuple[type, str]  # the spec class, and its name in errors

    _folders: tuple[Path, ...] = ()  # where the loaded figures that read files were saved
    _saved: Path | None = None  # the folder it was last saved to or loaded from, which holds its moved labels
    _source: Path | None = None  # the folder it was loaded from
    _homes: dict[str, Path] = {}  # that folder for a figure inside it, by the figure's id

    def __init__(self, doc: Figure | Compose | Page) -> None:
        expected, _ = self._holds
        if not isinstance(doc, expected):
            raise TypeError(
                f"{type(self).__name__} expects a typed {expected.__name__} spec, got {type(doc).__name__}")
        self._doc = doc

    def _with(self, **changes: object) -> Self:
        builder = copy.copy(self)
        builder._doc = self._doc.clone(**changes)
        return builder

    def _root(self, root: str | Path | None) -> str | Path | None:
        if root is None and len(self._folders) > 1:
            raise SpecValueError(
                f"these figures read files from different folders: {', '.join(map(str, self._folders))}. "
                "Put the files in one folder and pass it as root=")
        return self._folders[0] if root is None and self._folders else root

    def theme(self, ref: str) -> Self:
        return self._with(theme_ref=ref)

    def spec(self) -> Figure | Compose | Page:
        return self._doc

    def to_json(self) -> dict:
        return self._doc.to_wire()

    def save(self, dir: str | Path = "figures", *, overwrite: bool = False) -> Path:
        """Write ``<dir>/<id>/spec.json``.

        If the browser editor changed that file since a script last saved it, this
        raises an error rather than discarding those changes. ``overwrite=True``
        discards them.
        """
        if isinstance(self._doc, Compose):
            check_label_files(((), figure) for figure in with_children(self._doc)[1:])
        for part, label, name in ((part, *file) for part in with_children(self._doc) for file in named_files(part)):
            moved = "overrides" in label  # a file of moved labels
            home = self._homes.get(part.id) if moved else None
            # A script that saves its figure twice can have labels moved in either folder.
            again = moved and home is None and not self._folders and self._saved is not None
            for folder in (self._saved,) if again else self._folders if home is None else (home,):
                old, new = folder / name, Path(dir) / self._doc.id / name
                if old.is_file() and not new.exists():
                    raise ValueError(f"this figure reads {old}, which the saved copy would not find; "
                                     f"copy that file to {new} first")
                if again or overwrite:
                    continue
                if moved and new.exists() and not old.exists():
                    raise ValueError(f"the saved copy would take the label positions in {new}, which this figure "
                                     "does not have; move that file away, or save with overwrite=True to use it")
                if old.is_file() and old.read_bytes() != new.read_bytes():
                    raise ValueError(f"this figure reads {old}, but the saved copy would read {new}, which is "
                                     "different; copy the first over the second, or save with overwrite=True "
                                     "to use the second")
        path = _save_spec_payload(self._doc, dir, overwrite=overwrite, source=self._source)
        self._saved = path.parent
        if isinstance(self._doc, Page):  # its editor moves the labels in its own folder
            self._homes = {}
        return path

    save_spec = save

    @classmethod
    def load(cls, path: str | Path) -> Self:
        loaded = load_spec(path)
        if not isinstance(loaded, cls):
            raise TypeError(f"{path} holds {loaded._holds[1]}, not {cls._holds[1]}; "
                            f"use ff.{type(loaded).__name__}.load()")
        return loaded

    def resolve(
        self,
        *,
        root: str | Path | None = None,
        theme: "ResolvedTheme | None" = None,
    ) -> "Document":
        from finalfigure.api import resolve  # noqa: PLC0415

        return resolve(self, root=root, theme=theme)

    def to_svg(
        self,
        *,
        width_pt: float | None = None,
        root: str | Path | None = None,
        theme: "ResolvedTheme | None" = None,
    ) -> str:
        from finalfigure.api import to_svg  # noqa: PLC0415

        return to_svg(self, root=root, theme=theme, width_pt=width_pt)

    def to_pdf(
        self,
        *,
        width_pt: float | None = None,
        root: str | Path | None = None,
        theme: "ResolvedTheme | None" = None,
    ) -> bytes:
        from finalfigure.api import to_pdf  # noqa: PLC0415

        return to_pdf(self, root=root, theme=theme, width_pt=width_pt)

    def to_png(
        self,
        *,
        root: str | Path | None = None,
        theme: "ResolvedTheme | None" = None,
        dpi: float = 144.0,
    ) -> bytes:
        from finalfigure.api import to_png  # noqa: PLC0415

        return to_png(self, root=root, theme=theme, dpi=dpi)

    def to_html(
        self,
        *,
        root: str | Path | None = None,
        theme: "ResolvedTheme | None" = None,
    ) -> str:
        from finalfigure.api import to_html  # noqa: PLC0415

        return to_html(self, root=root, theme=theme)

    def savefig(
        self,
        path: str | Path,
        *,
        root: str | Path | None = None,
        theme: "ResolvedTheme | None" = None,
        dpi: float | None = None,
    ) -> Path:
        from finalfigure.api import savefig  # noqa: PLC0415

        return savefig(self, path, root=root, theme=theme, dpi=dpi)


class _Styled(_Exportable):
    """The settings that a figure and a page share."""

    def style(self, **settings: float) -> Self:
        """Override global text and stroke sizes in physical points. On a page these are
        defaults, and a figure's own style wins."""
        return self._with(style={**self._doc.style, **settings})

    def checks(
        self, *, type_sizes: Sequence[float] | None = None, overlaps: bool = False, trimmed: bool = False,
        image_dpi: float | None = None,
    ) -> Self:
        """Fail to resolve when the drawing breaks a rule; see ``finalfigure.check``."""
        rules = {"type_sizes": type_sizes, "overlaps": overlaps, "trimmed": trimmed,
                 "image_dpi": image_dpi}
        return self._with(checks={
            name: rule for name, rule in rules.items() if rule is not None and rule is not False})

    def font(self, *paths_or_faces: str | Path | FontFace, root: str | Path | None = None) -> Self:
        """Use one font family, from its static font files, for all text."""
        from finalfigure.font import font_face  # noqa: PLC0415

        faces = [item if isinstance(item, FontFace) else font_face(item, root=self._root(root)) for item in paths_or_faces]
        if not faces:
            raise ValueError("a custom font declaration requires at least one face")
        check_font_faces(faces)
        return self._with(fonts=faces)


class FigureBuilder(_Styled):
    _holds = Figure, "a figure"
    _default_channels: dict[str, object] = {}

    def __init__(self, data: object = None, *, id: str = "figure", **channel_kwargs: object) -> None:
        self._doc = Figure(id="figure" if id is None else id, data=coerce_data(data))
        self._default_channels = channel_kwargs

    @classmethod
    def _wrap(cls, fig: Figure) -> Self:
        builder = cls.__new__(cls)
        builder._doc = fig
        return builder

    def add(
        self,
        mark: Mark,
        *transforms: TransformSpec,
        key: str | None = None,
        path_id: str | None = None,
        **channels,
    ) -> "FigureBuilder":
        for t in transforms:
            if not isinstance(t, TransformSpec):
                raise SpecValueError(
                    "add() positional arguments must be TransformSpec instances "
                    f"(ff.bin(), ff.aggregate()); got {t!r} ({type(t).__name__})"
                )
        layer = Layer(
            mark=mark, channels={**self._default_channels, **channels}, key=key,
            path_id=path_id, transforms=transforms,
        )
        return self._with(layers=[*self._doc.layers, layer])

    def hist(self, field: str, *, count: int = 0, width: float = 0.0,
             start: float | None = None,
             corner_radius: float = DEFAULT_BAR_RADIUS_PT,
             fill: str = "") -> "FigureBuilder":
        """Add a histogram: a rectangle per bin of the ``ff.bin`` transform."""
        return self.add(
            rect_xy(fill=fill, corner_radius=corner_radius, round_end="y2"),
            bin_transform(field, count=count, width=width, start=start),
            x="bin_start", x2="bin_end", y="zero", y2="count",
        )

    def regression(
        self,
        x: str,
        y: str,
        *,
        ci: float = 0.95,
        band: bool = True,
    ) -> "FigureBuilder":
        """Add one least-squares line through all the points, whatever their colors, and,
        unless ``band=False``, the confidence band of its mean behind it."""
        builder = self
        if band:
            builder = builder.add(
                area(fill="#4c78a8", fill_opacity=0.2),
                regress_transform(x, y, output="band", ci=ci),
                key="regression-band",
                x="x",
                y="ci_lo",
                y2="ci_hi",
            )
        return builder.add(
            line(ink="#4c78a8"),
            regress_transform(x, y, output="line", ci=ci),
            x="x",
            y="fit",
        )

    def sina(
        self,
        value: str,
        by: str,
        levels: Sequence[str],
        *,
        halfwidth: float = 0.38,
        bandwidth: float = 0.0,
        key: str | None = None,
        r: float = 2.1,
        fill: str = "#3969AC",
    ) -> "FigureBuilder":
        """Add every value as a dot, and a line at the median, for each level.

        Dots spread as wide as the values are dense, up to ``halfwidth``, so each level has
        the shape of its distribution. ``r`` is the dot radius; use about 1.4 for hundreds of
        values per level and 1 for thousands.
        """
        names = [str(level) for level in levels]
        builder = self.add(
            point(r=r, fill=fill), sina_transform(value, by, names, halfwidth=halfwidth, bandwidth=bandwidth, key=key),
            x="place", y="value")
        # A white edge keeps the median line clear of the dots. It is thinner than a dot, so
        # that a dot on the median shows.
        thin = min(1.0, r / 2.1)
        for ink, width, reach in (("#FFFFFF", 2.5, 0.3), ("", 1.75, 0.29)):
            builder = builder.add(
                segment(width=round(width * thin, 2), ink=ink), box_stats_transform(value, by, names, box_halfwidth=reach),
                key="key_median", x="x_lo", x2="x_hi", y="median")
        return builder._name_centers(names, halfwidth).guide(grid="x")

    def boxplot(
        self,
        value: str,
        by: str,
        levels: Sequence[str],
        *,
        box_halfwidth: float = 0.3,
        whisker: float = 1.5,
        key: str | None = None,
        fill: str = "#a9c5e3",
        stroke_width: float = 1.0,
    ) -> "FigureBuilder":
        """Add Tukey box plots: a box, a median, two whiskers and any outliers per level.

        ``fill`` colors the boxes and outliers, and ``stroke_width`` outlines the boxes. Medians and
        whiskers use the theme ink.
        """
        names = [str(level) for level in levels]
        summary = box_stats_transform(value, by, names, box_halfwidth=box_halfwidth, whisker=whisker)
        builder = self.add(
            rect_xy(fill=fill, stroke_width=stroke_width), summary, x="x_lo", x2="x_hi", y="q1", y2="q3")
        builder = builder.add(segment(), summary, key="key_median", x="x_lo", x2="x_hi", y="median")
        builder = builder.add(segment(), summary, key="key_whisker_hi", x="center", y="q3", y2="hi")
        builder = builder.add(segment(), summary, key="key_whisker_lo", x="center", y="lo", y2="q1")
        builder = builder.add(
            point(r=1.8, fill=fill, stroke_width=0.5), box_stats_transform(value, by, names, output="outliers", whisker=whisker, key=key),
            x="center", y="value")
        return builder._name_centers(names, box_halfwidth)

    def violin(
        self,
        value: str,
        by: str,
        levels: Sequence[str],
        *,
        halfwidth: float = 0.4,
        bandwidth: float = 0.0,
        grid: Sequence[float] | None = None,
    ) -> "FigureBuilder":
        """Add one density shape per level, each as wide as the others at its peak."""
        names = [str(level) for level in levels]
        if not names or len(set(names)) != len(names):
            raise SpecValueError(f"violin levels need at least one name and no repeats, got {names}")
        builder = self
        for index, level in enumerate(names):
            edges = density_transform(
                value, bandwidth=bandwidth, grid=grid, output="violin_edges", by=by, level=level,
                center=index, halfwidth=halfwidth)
            builder = builder.add(area(), edges, key=f"violin/{level}", x="pos_lo", x2="pos_hi", y="value")
        return builder._name_centers(names, halfwidth)

    def survival(
        self,
        time: str,
        event: str,
        by: str | None = None,
        *,
        band: bool = False,
        censored: bool = True,
        at_risk: bool = False,
        ci: float = 0.95,
    ) -> "FigureBuilder":
        """Add Kaplan-Meier curves: a step line per group, with a tick where follow-up ended.
        ``event`` is 1 or True where the event happened. ``band`` adds the confidence interval,
        and ``at_risk`` a table of the numbers still followed, under the axis."""
        group = {} if by is None else {"color": by}
        estimate = survival_transform(time, event, by, ci=ci)
        builder = self
        if band:
            builder = builder.add(area(fill_opacity=0.18, step=True), estimate, x="time", y="low", y2="high", **group)
        builder = builder.add(line(step=True), estimate, x="time", y="survival", **group)
        if censored:
            # An interval of no length leaves only its cap: a tick across the curve.
            builder = builder.add(segment(cap=5, width=1), survival_transform(time, event, by, output="censored"),
                                  x="time", x2="time", y="survival", **group)
        if at_risk:
            builder = builder.annotate(RiskTable(time=time, by=by))
        if "y" not in self._doc.scales:
            builder = builder.scale(y=linear(domain=[0, 100], ticks=[0, 25, 50, 75, 100]))
        return builder.guide(axis="y", title="Survival (%)")

    def dose_response(
        self,
        dose: str,
        response: str,
        by: str | None = None,
        *,
        bottom: float | None = None,
        top: float | None = None,
    ) -> "FigureBuilder":
        """Add the readings and a four-parameter logistic curve per group, on a log dose axis.
        ``bottom`` and ``top`` hold an end of the curve at a known value."""
        group = {} if by is None else {"color": by}
        builder = self if "x" in self._doc.scales else self.scale(x=log())
        fit = dose_response_transform(dose, response, by, bottom=bottom, top=top)
        return builder.add(line(), fit, x="dose", y="response", **group).add(point(), x=dose, y=response, **group)

    def _name_centers(self, levels: list[str], halfwidth: float) -> "FigureBuilder":
        """Label x positions 0, 1, 2... with the group drawn at each."""
        check_names(levels, "the levels have")
        margin = max(0.5, float(halfwidth))
        placed = self._doc.scales.get("x")
        if isinstance(placed, LinearScale) and placed.named:
            if list(placed.tick_labels) != levels:
                raise SpecValueError(f"this plot already places its groups in the order {list(placed.tick_labels)}; "
                                     f"use the same levels in the same order here, got {levels}")
            margin = max(margin, -placed.domain[0])
        return self.scale(x=linear(
            domain=[-margin, len(levels) - 1 + margin], ticks=range(len(levels)), tick_labels=levels).clone(named=True))

    def scale(self, **channel_to_scalespec: ScaleSpec) -> "FigureBuilder":
        for channel in channel_to_scalespec:
            if channel not in ("x", "y", "color"):
                raise SpecValueError(f"scale() takes x=, y=, or color=, got {channel}=")
        return self._with(scales={**self._doc.scales, **channel_to_scalespec})

    def annotate(self, annotation: Annotation) -> "FigureBuilder":
        return self._with(annotations=[*self._doc.annotations, annotation])

    def annotation_overrides(self, path: str | None) -> "FigureBuilder":
        """Set the Figure-level sidecar for typed manual annotation edits."""
        return self._with(annotation_overrides=path)

    def guide(self, **kw: object) -> "FigureBuilder":
        selectors = [name for name in ("axis", "legend", "grid") if name in kw]
        if len(selectors) != 1:
            raise SpecValueError(
                "guide() needs exactly one of axis=/legend=/grid=, "
                f"got {selectors or 'none'}"
            )

        kind = selectors[0]
        channel = kw.pop(kind)
        if kind != "legend" and channel not in ("x", "y", "none"):
            raise SpecValueError(f"guide({kind}=...) takes 'x', 'y', or 'none', got {channel!r}")
        allowed = {
            "axis": {"title", "ticks", "label_angle", "label_gap", "title_gap", "label_size",
                     "label_flush", "multiline_align", "tick_length", "tick_width"},
            "legend": {"title", "orient", "values", "label_size", "title_size"},
            "grid": {"title", "grid_dash"},
        }[kind]
        unsupported = sorted(set(kw) - allowed)
        if unsupported:
            names = ", ".join(repr(name) for name in unsupported)
            raise SpecValueError(
                f"guide({kind}=...) got unsupported option"
                f"{'s' if len(unsupported) != 1 else ''}: {names}"
            )

        orient = kw.get("orient", "")
        if orient not in ("", "top", "right", "top-grid", "bottom-grid"):
            raise SpecValueError("guide(legend=..., orient=...) takes 'top', 'right', 'top-grid' or 'bottom-grid'; "
                                 f"without it the theme places the legend; got {orient!r}")

        guide = Guide(kind=kind, channel=channel, **kw)
        return self._with(guides=[*self._doc.guides, guide])

    def profile(self, profile: "StyleProfile", *, root: str | Path | None = None
                ) -> "FigureBuilder":
        """Compile reusable project defaults into this figure's concrete spec."""
        from finalfigure.profiles import StyleProfile

        if not isinstance(profile, StyleProfile):
            raise TypeError("profile() requires a StyleProfile")
        return profile.apply(self, root=self._root(root))

    def size(self, w: float | str, h: float | str, unit: str = "in") -> "FigureBuilder":
        """Set physical size, expanding optional publication width/height presets."""
        if isinstance(w, str) or isinstance(h, str):
            factor = _page_unit(unit)
            w = _length(w, factor, "width", _PAGE_WIDTH_PRESETS)
            h = _length(h, factor, "height", _PAGE_HEIGHT_PRESETS)
            unit = "pt"
        return self._with(size=PhysicalSize(w, h, unit))

    def page_overflow(self, policy: str) -> "FigureBuilder":
        """Choose how final ink outside the physical page is handled.

        ``"error"`` is the default and rejects clipped output at resolve time.
        ``"clip"`` is an explicit opt-in for intentional bleed or faithful
        reproduction of a source artifact that itself clips.
        """
        return self._with(page_overflow=policy)

    def frame(self, left: float, right: float, top: float, bottom: float) -> "FigureBuilder":
        """Put the plot at fixed margins in points from the page edges. Without this the
        margins fit the axis labels and legend."""
        if isinstance(self._doc.layout, FacetGrid):
            raise ValueError("frame() would replace the panels from facet(); their margins fit the labels")
        return self.layout(DeclaredPanel(left=left, right=right, top=top, bottom=bottom))

    def layout(self, layout_spec: LayoutSpec) -> "FigureBuilder":
        """Set where the plot or its panels sit; ``frame()`` and ``facet()`` are shorter."""
        return self._with(layout=layout_spec)

    def facet(
        self,
        field: str,
        *,
        cols: int = 2,
        order: Sequence[str] | None = None,
        frame: bool | None = None,
        strip_fill: str = "",
        panel_fill: str = "",
    ) -> "FigureBuilder":
        """Split layers by field into a grid of panels with shared scales. ``frame=False`` draws
        plain panel names, without the theme's strip and box."""
        return self.layout(facet_grid(
            field, cols=cols, order=order, frame=frame,
            strip_fill=strip_fill, panel_fill=panel_fill,
        ))


class ComposeBuilder(_Exportable):
    """A grid of independent figures, from ``ff.compose()``."""

    _holds = Compose, "a composite"


def _cells(value: object, what: str) -> Sequence:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise TypeError(f"{what} must be a list, got {value!r}")
    return value


def _folders_of(plots: Iterable[object]) -> tuple[Path, ...]:
    """The folders that figures on one page read their files from, other than their moved labels."""
    readers = [plot for plot in plots if any(
        label != "Annotation overrides"
        for part in with_children(getattr(plot, "_doc", plot)) for label, _ in named_files(part))]
    found = [getattr(plot, "_folders", ()) for plot in readers]
    folders = {folder for own in found for folder in own}
    if folders and not all(found):  # the rest read from the folder the script runs in
        folders.add(Path.cwd())
    return tuple(sorted(folders))


def _cell_figure(cell: object, where: str) -> Figure:
    if isinstance(cell, FigureBuilder):
        return cell.spec()
    if isinstance(cell, Figure):
        return cell
    if isinstance(cell, (_Exportable, Compose, Page)):
        raise TypeError(f"{where} cannot be a nested composite or page")
    raise TypeError(f"{where} must be a figure, got {type(cell).__name__}")


def compose(
    rows: Sequence[Sequence[FigureBuilder | Figure]],
    *,
    id: str = "composite",
    gutter: float | None = None,
    labels: str | None = None,
    label_size: float | None = None,
    label_weight: int = 700,
) -> ComposeBuilder:
    """Place figures in rows, each at its own size."""
    builder = ComposeBuilder(Compose(
        id=id,
        gutter_pt=gutter,
        labels=labels,
        label_size_pt=label_size,
        label_weight=label_weight,
        rows=[[_cell_figure(cell, f"compose rows[{r}][{c}]")
               for c, cell in enumerate(_cells(row, f"compose rows[{r}]"))]
              for r, row in enumerate(_cells(rows, "compose rows"))],
    ))
    cells = [cell for row in rows for cell in row]
    builder._homes = {cell.spec().id: cell._saved for cell in cells if getattr(cell, "_saved", None)}
    builder._folders = _folders_of(cells)
    return builder


# Presets are builder-time macros. A preset name never
# reaches the wire, so a later table change cannot alter a saved page. Values
# are points; the inch equivalents are pinned by a test.
_PAGE_SIZE_PRESETS: dict[str, tuple[float, float]] = {
    "letter": (612.0, 792.0),  # 8.5 x 11 in
}

_PAGE_WIDTH_PRESETS: dict[str, float] = {
    "full-width": 468.0,  # Letter minus two 1-inch margins: 6.5 in
    "half-width": 234.0,  # 3.25 in
    "two-thirds-width": 312.0,
    "third-width": 156.0,
    "nature-one-column": 89 * PT_PER_UNIT["mm"],
    "nature-two-column": 183 * PT_PER_UNIT["mm"],
    "science-one-column": 90 * PT_PER_UNIT["mm"],
    "science-two-column": 184 * PT_PER_UNIT["mm"],
}

_PAGE_HEIGHT_PRESETS: dict[str, float] = {
    "full-height": 648.0,  # Letter minus two 1-inch margins: 9 in
    "half-height": 324.0,
    "two-thirds-height": 432.0,
    "third-height": 216.0,
}

_PAGE_LABEL_FORMS: dict[str, tuple[str, str, str]] = {
    "A": ("upper", "", ""),
    "a": ("lower", "", ""),
    "1": ("decimal", "", ""),
    "(A)": ("upper", "(", ")"),
    "(a)": ("lower", "(", ")"),
}


_JOURNAL_LETTERS = {
    "nature": PanelLetters(sequence="lower", size_pt=8.0),
    "science": PanelLetters(sequence="upper", size_pt=9.0),
    "nejm": PanelLetters(sequence="upper", size_pt=8.5),
}


def _page_unit(unit: str) -> float:
    """Points per unit."""
    if unit not in PT_PER_UNIT:
        valid = ", ".join(repr(name) for name in sorted(PT_PER_UNIT))
        raise SpecValueError(f"page unit must be one of {valid}; got {unit!r}")
    return PT_PER_UNIT[unit]


def _length(value: object, factor: float, label: str, presets: dict[str, float] | None = None) -> float:
    """A length in points, from a number of units or the name of a preset."""
    if isinstance(value, str) and presets is not None:
        if value not in presets:
            valid = ", ".join(repr(name) for name in presets)
            raise SpecValueError(f"unknown {label} preset {value!r}; valid presets: {valid}")
        return presets[value]
    if isinstance(value, bool) or not isinstance(value, Real):
        raise SpecValueError(f"{label} must be a number, got {value!r} ({type(value).__name__})")
    length = float(value) * factor
    if not math.isfinite(length):
        raise SpecValueError(f"{label} must be finite, got {value!r}")
    return length


class PageBuilder(_Styled):
    """One physical page of figures, from ``ff.page()``."""

    _holds = Page, "a page"

    def theme(self, ref: str) -> Self:
        """Set the look of every panel. ``"nature"``, ``"science"`` and ``"nejm"`` also letter
        the panels the way that journal does."""
        letters = _JOURNAL_LETTERS.get(ref)
        return self._with(theme_ref=ref, **({"panel_letters": letters} if letters else {}))

    def _with(self, **changes: object) -> Self:
        builder = super()._with(**changes)
        # One page has one theme and one font family, whatever its figures were made with.
        shared = {name: getattr(builder._doc, name) for name in ("theme_ref", "fonts") if name in changes}
        if shared:
            builder._doc = _rewrite_page_children(builder._doc, lambda child: child.clone(**shared))
        builder._doc.check()
        return builder

    def row(
        self,
        figures: Sequence["FigureBuilder | Figure"],
        *,
        widths: Sequence[str | float],
        height: float | str,
        gap: float = 0.0,
        unit: str = "in",
        titles: Sequence[str] | None = None,
    ) -> "PageBuilder":
        """Append one row, copying each figure at its size on the page. ``titles`` go after the
        panel letters."""
        figures, widths = _cells(figures, "page row figures"), _cells(widths, "page row widths")
        if len(widths) != len(figures):
            raise SpecValueError(
                f"page row needs one width per figure; got {len(widths)} widths for {len(figures)} figures")
        titles = [""] * len(figures) if titles is None else _cells(titles, "page row titles")
        if len(titles) != len(figures):
            raise SpecValueError(
                f"page row needs one title per figure; got {len(titles)} titles for {len(figures)} figures")
        factor = _page_unit(unit)
        height_pt = _length(height, factor, "page row height", _PAGE_HEIGHT_PRESETS)
        gap_pt = _length(gap, factor, "page row gap")
        cells = []
        for index, (cell, width, title) in enumerate(zip(figures, widths, titles)):
            width_pt = _length(width, factor, f"page row widths[{index}]", _PAGE_WIDTH_PRESETS)
            cells.append(PageCell(figure=_cell_figure(cell, f"page row figures[{index}]").clone(
                size=PhysicalSize(width_pt, height_pt, "pt"),
                theme_ref=self._doc.theme_ref,
                fonts=self._doc.fonts,
            ), **({"title": title} if title else {})))
        builder = self._with(rows=[*self._doc.rows, PageRow(gap_pt=gap_pt, cells=cells)])
        builder._folders = _folders_of([self, *figures])
        # A page has its own label positions, but starts from those of a figure loaded onto it.
        builder._homes = self._homes | {
            figure.spec().id: figure._saved for figure in figures if getattr(figure, "_folders", ())}
        return builder


def image(
    path: str | Path,
    data: object = None,
    *,
    width: float = 3.25,
    unit: str = "in",
    label: str = "",
    pixel_size: float | None = None,
    scale_bar: float | None = None,
    scale_unit: str = "µm",
    ink: str = "#ffffff",
    margins: Sequence[float] = (0.0, 0.0, 0.0, 0.0),
    id: str = "image",
    root: str | Path | None = None,
) -> FigureBuilder:
    """A figure that shows a PNG or JPEG file, whole and in proportion, ``width`` wide.

    ``label`` is written at its top left. ``scale_bar`` draws a bar that long, in
    ``scale_unit``, for which ``pixel_size`` says how much one pixel shows. ``margins`` leave
    room at the left, right, top and bottom, in points. Marks added to the figure use the
    picture's pixels as x and y, from its top left corner, and ``data`` can hold them."""
    from finalfigure.images import read_image  # noqa: PLC0415

    relative, file = resource_under_root(path, root, label="Image")
    raw = file.read_bytes()
    try:
        picture = read_image(raw)
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from None
    panel = ImagePanel(path=relative, sha256=hashlib.sha256(raw).hexdigest(), margins_pt=margins, label=label,
                       pixel_size=pixel_size, scale_bar=scale_bar, unit=scale_unit, ink=ink)
    left, right, top, bottom = panel.margins_pt
    width_pt = _length(width, _page_unit(unit), "image width", _PAGE_WIDTH_PRESETS)
    height_pt = (width_pt - left - right) * picture.rows / picture.cols + top + bottom
    if width_pt <= left + right:
        raise ValueError("the image margins leave no room for the image")
    return FigureBuilder({"image": [relative]} if data is None else data, id=id).layout(panel).size(width_pt, height_pt, "pt")


def _rewrite_page_children(doc: Page, change: Callable[[Figure], Figure]) -> Page:
    """The page with each figure replaced by ``change`` of it. Panel labels stay."""
    return doc.clone(rows=[
        row.clone(cells=[cell.clone(figure=change(cell.figure)) for cell in row.cells]) for row in doc.rows
    ])


def page(
    *,
    size: str | Sequence[float],
    id: str = "page",
    margins: float | Sequence[float] = 0.0,
    row_gap: float = 0.0,
    unit: str = "in",
    labels: str | None = None,
    label_size: float | None = None,
    label_weight: int | None = None,
) -> PageBuilder:
    """Start one page of a fixed physical size. ``size`` is ``"letter"`` or a width and a
    height; ``margins`` is one number, or the left, right, top and bottom ones."""
    factor = _page_unit(unit)
    if isinstance(size, str):
        if size not in _PAGE_SIZE_PRESETS:
            valid = ", ".join(repr(name) for name in _PAGE_SIZE_PRESETS)
            raise SpecValueError(f"unknown page size preset {size!r}; valid presets: {valid}")
        width_pt, height_pt = _PAGE_SIZE_PRESETS[size]
    else:
        if not isinstance(size, Sequence) or len(size) != 2:
            raise TypeError(f"page size must be a preset name or a (width, height) pair, got {size!r}")
        width_pt, height_pt = (
            _length(size[0], factor, "page size width", _PAGE_WIDTH_PRESETS),
            _length(size[1], factor, "page size height", _PAGE_HEIGHT_PRESETS))

    if isinstance(margins, Real):
        margins = (margins,) * 4
    if not isinstance(margins, Sequence) or len(margins) != 4:
        raise TypeError(f"page margins must be one value or four values (left, right, top, bottom), got {margins!r}")
    margins_pt = [_length(value, factor, f"page margins[{index}]") for index, value in enumerate(margins)]

    letters: PanelLetters | None = None
    if labels is not None:
        if labels not in _PAGE_LABEL_FORMS:
            valid = ", ".join(repr(form) for form in _PAGE_LABEL_FORMS)
            raise SpecValueError(f"page labels must be one of {valid}; got {labels!r}")
        sequence, prefix, suffix = _PAGE_LABEL_FORMS[labels]
        style: dict = {}
        if label_size is not None:
            style["size_pt"] = label_size
        if label_weight is not None:
            style["weight"] = label_weight
        letters = PanelLetters(
            sequence=sequence, prefix=prefix, suffix=suffix, **style
        )
    elif label_size is not None or label_weight is not None:
        raise SpecValueError(
            "page label_size and label_weight require labels="
        )

    return PageBuilder(
        Page(
            id=id,
            size=PhysicalSize(width_pt, height_pt, "pt"),
            margins_pt=margins_pt,
            row_gap_pt=_length(row_gap, factor, "page row_gap"),
            panel_letters=letters,
        )
    )


def load_spec(path: str | Path) -> FigureBuilder | ComposeBuilder | PageBuilder:
    """Load a saved figure, composite or page. It looks for its label positions beside the file,
    and for its data, images and fonts too, unless a drawing function is given another ``root``."""
    builder = read_spec(Path(path).read_bytes())
    builder._saved = Path(path).absolute().parent
    builder._source = Path(path).resolve().parent
    builder._folders = (builder._saved,)
    builder._homes = {figure.id: builder._saved for figure in with_children(builder._doc)[1:]}
    return builder


def read_spec(data: bytes) -> FigureBuilder | ComposeBuilder | PageBuilder:
    doc = from_json(strict_json(data))
    if isinstance(doc, Compose):
        return ComposeBuilder(doc)
    return PageBuilder(doc) if isinstance(doc, Page) else FigureBuilder._wrap(doc)
