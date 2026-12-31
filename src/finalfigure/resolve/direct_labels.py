"""Direct labels: saved positions, placement and drawing."""

from dataclasses import replace
from pathlib import Path

from finalfigure import guides
from finalfigure.annotation_overrides import load_all_annotation_positions
from finalfigure.geom import Group, Path as IRPath, Pos, Rect, Stroke
from finalfigure.labels.overrides import load_overrides
from finalfigure.labels.place import PADDING_PT, Anchor, Obstacle, Pin, place_labels
from finalfigure.spec.data import Table
from finalfigure.spec.datasource import _resolve_under_root
from finalfigure.spec.nodes import DirectLabel, Figure, Point
from finalfigure.text import line_height, measure_pt
from finalfigure.theme import ResolvedTheme
from finalfigure.resolve.pipeline import _field_name


def _direct_label(fig: Figure) -> DirectLabel | None:
    label = next((note for note in fig.annotations if isinstance(note, DirectLabel)), None)
    if label is None:
        return None
    index = label.from_layer
    if index != int(index) or not 0 <= index < len(fig.layers):
        raise ValueError("DirectLabel from_layer must be an integer selecting an existing layer")
    if not isinstance(fig.layers[int(index)].mark, Point):
        raise ValueError("DirectLabel from_layer must select a Point layer")
    return label


def direct_label_group(
    fig: Figure,
    label: DirectLabel,
    points: dict[str, tuple[float, float]],
    obstacles: tuple[Obstacle, ...],
    table: Table,
    panel: Rect,
    inter: bytes,
    th: ResolvedTheme,
    root: Path,
) -> Group:
    """Label each point (key -> page position). Leaders come first, behind the text."""
    names = map(str, table.column(_field_name(label.text), printed=True).values)
    texts = {
        key: text for key, text in zip(table.keys, names, strict=True)
        if key in points and text.strip()
    }
    keyed = bool(fig.layers[int(label.from_layer)].key)
    # Without a key, rows are only numbered, so go by what is drawn. Else moving a row would
    # move the labels.
    order = sorted(texts) if keyed else sorted(texts, key=lambda key: (points[key], texts[key]))
    size = th.label_size_pt
    height = line_height(inter, size)
    placements = place_labels(
        tuple(Anchor(key, *points[key]) for key in order),
        {key: (measure_pt(inter, text, size), height) for key, text in texts.items()},
        tuple(sorted(obstacles, key=lambda circle: (circle.x, circle.y))),
        _load_pins(label, root, annotation_overrides=fig.annotation_overrides, has_key=keyed),
        (panel.x, panel.y, panel.w, panel.h),
    )
    stroke = Stroke(color=th.leader_gray, width=th.leader_width_pt)
    items: list[tuple[Pos, object]] = [
        (Pos(0.0, 0.0), IRPath(verbs=("M", "L"), points=placed.leader, stroke=stroke))
        for placed in placements if placed.leader is not None
    ]
    ascent = guides._ascent(inter, size)
    for placed in placements:
        anchor_x, anchor_y = points[placed.key]
        # Everything after the fill is for the review editor and never enters the IR JSON.
        run = replace(
            guides.ir_glyphrun(inter, texts[placed.key], size, "label", th.ink),
            key=placed.key,
            drag_dx=placed.dx,
            drag_dy=placed.dy,
            annotation_id=label.id,
            anchor_x=anchor_x,
            anchor_y=anchor_y,
            translatable=label.id is not None and fig.annotation_overrides is not None,
        )
        items.append((Pos(placed.box.x0 + PADDING_PT, placed.box.y0 + PADDING_PT + ascent), run))
    return Group(role="annotation", id="labels", items=tuple(items))


def saved_file(root: Path, relative: str, label: str) -> Path | None:
    """A file of saved positions, or None if nothing has been saved yet."""
    path = Path(relative) if Path(relative).is_absolute() else _resolve_under_root(root, relative, label=label)
    if not path.exists():
        return None
    if not path.is_file():
        raise ValueError(f"{label} path must name a regular file, got {path}")
    return path


def _load_pins(
    dl: DirectLabel,
    root: Path,
    *,
    annotation_overrides: str | None = None,
    has_key: bool = True,
) -> tuple[Pin, ...]:
    """The saved positions of these labels, from the figure's shared file or the label's own
    older one. Without a key column, a saved position would belong to a row number and move
    to another label when the rows are reordered."""
    if not has_key and (
        dl.overrides is not None or (dl.id is not None and annotation_overrides is not None)
    ):
        raise ValueError(
            "saved label positions need a key that names each point; add "
            "key='your-id-column' to the Point layer"
        )
    if annotation_overrides is not None:
        path = saved_file(root, annotation_overrides, "Annotation overrides")
        positions = load_all_annotation_positions(path).get(dl.id, {}) if path else {}
        return tuple(Pin(key, at.dx_pt, at.dy_pt) for key, at in sorted(positions.items()))
    if dl.overrides is None:
        return ()
    path = saved_file(root, dl.overrides, "DirectLabel overrides")
    saved = load_overrides(str(path)) if path else {}
    return tuple(Pin(key, at.dx, at.dy) for key, at in sorted(saved.items()) if at.pin)
