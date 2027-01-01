"""The figure settings the browser editor shows and changes."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

from finalfigure.font import font_face, load_faces
from finalfigure.resolve.cartesian._chrome import _grid_control, _tick_theme
from finalfigure.resolve.pipeline import _axis_titles
from finalfigure.resolve.style import validate_style_figure
from finalfigure.scales.ticks import tick_texts
from finalfigure.spec.builder import _PAGE_HEIGHT_PRESETS, _PAGE_WIDTH_PRESETS
from finalfigure.spec.nodes import (
    Figure, FontFace, Guide, Line, LinearScale, Page, PhysicalSize, Point, Text,
)
from finalfigure.spec.properties import Bool, Enum, Float, List, Nullable, Property, Settings, Str
from finalfigure.spec.style import STYLE
from finalfigure.theme import resolve_theme

_AXIS: dict[str, Property] = {
    "title": Str(), "min": Float(), "max": Float(), "ticks": List(Float(), min_items=1),
    "tick_format": Enum("number", "percent"), "show_ticks": Bool(), "show_grid": Bool(),
}
# A size set to null follows the page or the author again.
SIZES: dict[str, Property] = {key: Nullable(value) for key, value in STYLE.items()}
PANEL_SETTINGS = SIZES | {f"{axis}_{name}": value for axis in ("x", "y") for name, value in _AXIS.items()}
FIGURE_SETTINGS = PANEL_SETTINGS | {"width_in": Float(gt=0), "height_in": Float(gt=0), "font": Str()}


def figures_of(document: Figure | Page) -> list[Figure]:
    if isinstance(document, Figure):
        return [document]
    return [cell.figure for row in document.rows for cell in row.cells]


def read_changes(changes: object, allowed: dict[str, Property]) -> dict:
    if not changes:
        raise ValueError("changes must not be empty")
    return Settings(allowed).validate(changes)


def unavailable_reason(figure: Figure) -> str | None:
    try:
        validate_style_figure(figure)
    except ValueError as exc:
        return str(exc)
    for axis in ("x", "y"):
        scale = figure.scales.get(axis)
        if not isinstance(scale, LinearScale) or not scale.domain or not scale.ticks:
            return "Figure settings require explicit linear x and y limits and ticks."
    return None


def font_choices(owner: Figure | Page, root: Path) -> dict[str, tuple[str, list[FontFace]]]:
    """The usable font families in the root's ``fonts`` folder, by their regular file."""
    choices: dict[str, tuple[str, list[FontFace]]] = {"inter": ("Inter", [])}
    families: dict[str, dict[int, FontFace]] = {}
    folder = root / "fonts"
    for path in sorted(folder.iterdir()) if folder.is_dir() else ():
        if path.suffix.lower() not in {".ttf", ".otf"} or not path.is_file():
            continue
        try:
            face = font_face(path, root=root)
        except (ValueError, OSError):
            continue
        families.setdefault(face.family, {}).setdefault(face.weight, face)
    for family, weights in sorted(families.items()):
        if 400 not in weights:
            continue
        faces = [weights[weight] for weight in sorted(weights)]
        try:
            load_faces(faces, root)
        except (ValueError, OSError):
            continue
        choices[weights[400].path] = (family, faces)
    if owner.fonts:
        # The current family can live elsewhere under the root.
        load_faces(owner.fonts, root)
        choices[_current_font(owner)] = (owner.fonts[0].family, owner.fonts)
    return choices


def _current_font(owner: Figure | Page) -> str:
    return next((face.path for face in owner.fonts if face.weight == 400), "inter")


def font_state(owner: Figure | Page, root: Path) -> dict[str, object]:
    options = font_choices(owner, root)
    return {
        "font": _current_font(owner),
        "font_options": [{"value": path, "label": family} for path, (family, _) in options.items()],
    }


def chosen_fonts(owner: Figure | Page, root: Path, path: str) -> list[FontFace]:
    choices = font_choices(owner, root)
    if path not in choices:
        raise ValueError(f"font must be one of {', '.join(choices)}; got {path!r}")
    return choices[path][1]


def _format_ticks(ticks: Sequence[float], style: str) -> list[str]:
    if style == "number":
        return tick_texts(ticks)
    labels = [f"{tick * 100:g}%" for tick in ticks]
    if len(set(labels)) < len(set(ticks)):
        # Scaling the float first can itself collapse adjacent ticks.
        return [f"{Decimal(str(tick)).scaleb(2):f}%" for tick in ticks]
    return labels


def _tick_format(scale: LinearScale) -> str:
    if not scale.tick_labels:
        return "number"
    for style in ("number", "percent"):
        if scale.tick_labels == _format_ticks(scale.ticks, style):
            return style
    return "custom"


def _shared(values: Sequence[float], default: float) -> float | None:
    """The one size all the marks have, or None when they differ."""
    unique = set(values) or {default}
    return unique.pop() if len(unique) == 1 else None


def style_values(owner: Figure | Page, figures: list[Figure]) -> dict[str, object]:
    theme = resolve_theme(owner.theme_ref)
    label_sizes = [theme.label_size_pt] if any(figure.annotations for figure in figures) else []
    point_sizes: list[float] = []
    line_widths: list[float] = []
    for mark in (layer.mark for figure in figures for layer in figure.layers):
        if isinstance(mark, Point):
            point_sizes += (mark.r, *(mark.series_r or {}).values())
        elif isinstance(mark, Line):
            line_widths += (mark.width, *(mark.series_width or {}).values())
        elif isinstance(mark, Text) and mark.content:
            label_sizes.append(mark.size or theme.label_size_pt)
    tick_size = theme.tick_label_size_pt
    return {
        "label_size_pt": _shared(label_sizes, theme.label_size_pt),
        "tick_label_size_pt": theme.label_size_pt if tick_size is None else tick_size,
        "title_size_pt": theme.title_size_pt,
        "axis_width_pt": theme.axis_width_pt,
        "gridline_width_pt": theme.gridline_width_pt,
        "leader_width_pt": theme.leader_width_pt,
        "point_radius_pt": _shared(point_sizes, theme.marker_r),
        "line_width_pt": _shared(line_widths, 1.5),
        **owner.style,
    }


def panel_values(figure: Figure) -> dict[str, object]:
    """Every setting in ``PANEL_SETTINGS`` as the figure is drawn now."""
    values = style_values(figure, [figure])
    theme = resolve_theme(figure.theme_ref)
    hidden_grids, _, _ = _grid_control(figure)
    for axis, title in zip(("x", "y"), _axis_titles(figure, figure.layers, ""), strict=True):
        scale = figure.scales[axis]
        values.update({
            f"{axis}_title": title,
            f"{axis}_min": scale.domain[0],
            f"{axis}_max": scale.domain[1],
            f"{axis}_ticks": scale.ticks,
            f"{axis}_tick_format": _tick_format(scale),
            f"{axis}_show_ticks": _tick_theme(figure, theme, axis).show_ticks,
            f"{axis}_show_grid": axis not in hidden_grids,
        })
    return values


def _size_presets(presets: dict[str, float], axis: str) -> list[dict[str, object]]:
    return [
        {
            "value": points / 72.0,
            "label": f"{name.removesuffix(f'-{axis}').replace('-', ' ').capitalize()} · {round(points / 72.0, 3):g} in",
        }
        for name, points in presets.items()
    ]


def settings_state(figure: Figure | Page, root: Path) -> dict[str, object]:
    if isinstance(figure, Page):
        return {"available": False}
    reason = unavailable_reason(figure)
    if reason:
        return {"available": False, "reason": reason}
    fonts = font_state(figure, root)
    return {
        "available": True,
        "values": {
            "width_in": figure.size.width_pt() / 72.0,
            "height_in": figure.size.height_pt() / 72.0,
            "font": fonts["font"],
            **panel_values(figure),
        },
        "font_options": fonts["font_options"],
        "size_presets": {
            "width": _size_presets(_PAGE_WIDTH_PRESETS, "width"),
            "height": _size_presets(_PAGE_HEIGHT_PRESETS, "height"),
        },
    }


def _edit_scale(scale: LinearScale, axis: str, changes: dict) -> LinearScale:
    old_lo, old_hi = scale.domain
    lo, hi = changes.get("min", old_lo), changes.get("max", old_hi)
    # An axis an author reversed stays reversed, and typing a limit cannot reverse one.
    if lo == hi or (lo < hi) != (old_lo < old_hi):
        side = "less" if old_lo < old_hi else "more"
        raise ValueError(f"{axis} minimum must be {side} than its maximum")
    ticks = changes.get("ticks", scale.ticks)
    if any(not min(lo, hi) <= tick <= max(lo, hi) for tick in ticks):
        raise ValueError(f"{axis} ticks must lie within its limits")
    scale = scale.clone(domain=[lo, hi])
    if "ticks" in changes or "tick_format" in changes:
        tick_format = changes.get("tick_format", _tick_format(scale))
        if tick_format == "custom":
            raise ValueError(f"Choose number or percent formatting when changing {axis} ticks")
        scale = scale.clone(ticks=ticks, tick_labels=_format_ticks(ticks, tick_format))
    return scale


def _edit_axis(figure: Figure, axis: str, changes: dict) -> Figure:
    if changes.keys() & {"min", "max", "ticks", "tick_format"}:
        scale = _edit_scale(figure.scales[axis], axis, changes)
        figure = figure.clone(scales={**figure.scales, axis: scale})
    guides = figure.guides
    shown = {setting: changes[name] for name, setting in (("title", "title"), ("show_ticks", "ticks"))
             if name in changes}
    if shown:
        last = next((g for g in reversed(guides) if g.kind == "axis" and g.channel == axis), None)
        # Keep a saved tick size separate from the switch that temporarily hides it.
        if last is None or (shown.get("ticks") is False and (last.tick_length or last.tick_width)):
            guides = [*guides, Guide(kind="axis", channel=axis, **shown)]
        else:
            guides = [g.clone(**shown) if g is last else g for g in guides]
    if "show_grid" in changes:
        hidden = {channel for channel in ("x", "y")
                  if (not changes["show_grid"] if channel == axis else channel in _grid_control(figure)[0])}
        # A grid guide with a color or dash styles the grid. Any other one hides an axis's lines.
        styled = [guide.clone(channel="all") for guide in guides
                  if guide.kind == "grid" and (guide.title or guide.grid_dash)]
        guides = [guide for guide in guides if guide.kind != "grid"] + styled
        guides += (Guide(kind="grid", channel=channel) for channel in sorted(hidden))
    return figure.clone(guides=guides)


def edit_style(style: dict[str, float], changes: dict) -> dict[str, float]:
    style = style | {key: value for key, value in changes.items() if key in STYLE}
    return {key: value for key, value in style.items() if value is not None}


def apply_settings(
    figure: Figure | Page, root: Path, changes: object, allowed: dict[str, Property] = FIGURE_SETTINGS,
) -> Figure:
    """``figure`` with only the changed settings written into it."""
    if isinstance(figure, Page):
        raise ValueError("a Page has page settings, not figure settings")
    reason = unavailable_reason(figure)
    if reason:
        raise ValueError(reason)
    changes = read_changes(changes, allowed)
    for axis in ("x", "y"):
        own = {name: changes[f"{axis}_{name}"] for name in _AXIS if f"{axis}_{name}" in changes}
        if own:
            figure = _edit_axis(figure, axis, own)
    if changes.keys() & {"width_in", "height_in"}:
        figure = figure.clone(size=PhysicalSize(
            changes.get("width_in", figure.size.width_pt() / 72.0),
            changes.get("height_in", figure.size.height_pt() / 72.0),
        ))
    if "font" in changes:
        figure = figure.clone(fonts=chosen_fonts(figure, root, changes["font"]))
    return figure.clone(style=edit_style(figure.style, changes))
