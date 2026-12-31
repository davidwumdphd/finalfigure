"""Editable point labels and constant text in a declared Cartesian frame."""

from dataclasses import replace
from pathlib import Path

from finalfigure.annotation_overrides import load_all_annotation_positions
from finalfigure.geom import GlyphRun, Group, Markers, Pos, Transform, _apply, _placed_items
from finalfigure.ink import path_ink
from finalfigure.labels.place import Obstacle
from finalfigure.resolve.direct_labels import _direct_label, direct_label_group, saved_file
from finalfigure.resolve.pipeline import ResolvedLayer
from finalfigure.spec.channels import Field, Value
from finalfigure.spec.data import Table, with_keys
from finalfigure.spec.nodes import DeclaredPanel, DirectLabel, Figure, Text

from ._marks import Plot, dot_reach


def _validate_text_annotations(fig: Figure) -> None:
    """Reject unsupported opt-ins before any resolver can discard their identity."""
    targets = [layer for layer in fig.layers
               if isinstance(layer.mark, Text) and layer.mark.id is not None]
    if not targets:
        return
    if any(layer.transforms for layer in fig.layers):
        raise ValueError("editable Text does not support transformed figures")
    if not isinstance(fig.layout, DeclaredPanel):
        raise ValueError("editable Text requires a declared Cartesian frame")
    for layer in targets:
        mark = layer.mark
        if mark.angle != 0:
            raise ValueError("editable Text does not support rotated labels")
        if not mark.content.strip():
            raise ValueError("editable Text requires non-empty content")
        if set(layer.channels) != {"x", "y"} or not all(
            isinstance(layer.channels[channel], Value) for channel in ("x", "y")
        ):
            raise ValueError("editable Text requires constant x/y channels only")


def _position_text_annotations(fig: Figure, plot: Plot, groups: list[Group], root: Path) -> list[Group]:
    """Translate existing text geometry; preserve alignment, font, and data anchors."""
    targets = [(index, layer.mark.id) for index, layer in enumerate(fig.layers)
               if isinstance(layer.mark, Text) and layer.mark.id is not None]
    if not targets:
        return groups
    positions = {}
    if fig.annotation_overrides is not None:
        path = saved_file(root, fig.annotation_overrides, "Annotation overrides")
        positions = load_all_annotation_positions(path) if path else {}
    result = list(groups)
    for index, annotation_id in targets:
        layer, group = plot.ir1.layers[index], groups[index]
        pin = positions.get(annotation_id, {}).get(annotation_id)
        dx, dy = (layer.dx, layer.dy) if pin is None else (pin.dx_pt, pin.dy_pt)
        anchor_x, anchor_y = plot.x(layer.x_const), plot.y(layer.y_const)
        items = []
        for pos, run in group.items:
            if not isinstance(run, GlyphRun) or group.transform != Transform():
                raise ValueError("editable Text requires one unrotated text run")
            items.append((Pos(pos.x + (dx - layer.dx), pos.y + (dy - layer.dy)), replace(
                run, key=annotation_id, annotation_id=annotation_id,
                anchor_x=anchor_x, anchor_y=anchor_y, drag_dx=dx, drag_dy=dy,
                translatable=fig.annotation_overrides is not None,
            )))
        result[index] = replace(group, items=tuple(items))
    return result


def _validate_direct_label(fig: Figure, table: Table) -> DirectLabel | None:
    if len({type(note) for note in fig.annotations}) != len(fig.annotations):
        raise ValueError("a figure can have one set of direct labels and one at-risk table")
    label = _direct_label(fig)
    if label is None:
        return None
    target = fig.layers[int(label.from_layer)]
    if any(layer.transforms for layer in fig.layers):
        raise ValueError("Cartesian DirectLabel does not support transformed figures")
    if len(fig.layers) > 1 and not target.key:
        raise ValueError("DirectLabel target Point requires an explicit stable key")
    if any(not str(key).strip() for key in with_keys(table, target.key).keys):
        raise ValueError("DirectLabel target Point keys must be non-empty")
    if not isinstance(label.text, Field):
        raise ValueError("Cartesian DirectLabel text must name an untransformed data field")
    table.column(label.text.name, printed=True)  # raises if the data has no such column
    return label


def _drawn_points(layer: ResolvedLayer, group: Group, plot: Plot) -> dict[str, Obstacle]:
    """Where each point was drawn and its radius, so that a label cannot disagree with its
    point. Points that the edge of the plot hides are left out."""
    radius = dot_reach(layer, plot.ir1.theme)
    panel = plot.panel
    points = {}
    for item, transform, *_ in _placed_items(group):
        if isinstance(item, Markers):
            ink = path_ink(plot.symbols[item.symbol_id].path)
            for key, at in zip(item.keys, item.positions, strict=True):
                x, y = _apply(transform, *at)
                if not plot.ir1.theme.clip_marks or (
                    panel.x - ink.x1 < x < panel.x + panel.w - ink.x0
                    and panel.y - ink.y1 < y < panel.y + panel.h - ink.y0
                ):
                    points[key] = Obstacle(x, y, radius + plot.ir1.theme.mark_padding_pt)
    return points


def _direct_label_group(
    fig: Figure, label: DirectLabel, plot: Plot, table: Table, mark_groups: list[Group], root: Path,
) -> Group:
    layers = plot.ir1.layers
    drawn = [_drawn_points(layer, group, plot) if layer.mark_kind == "point" else {}
             for layer, group in zip(layers, mark_groups, strict=True)]
    target = int(label.from_layer)
    return direct_label_group(
        fig, label, {key: (point.x, point.y) for key, point in drawn[target].items()},
        # Every drawn point is an obstacle, labeled or not.
        tuple(point for points in drawn for point in points.values()),
        layers[target].rows(table), plot.panel, plot.faces.regular, plot.ir1.theme, root,
    )
