"""Place a picture in a figure, and give the marks over it the picture's own pixels as axes."""

import hashlib
from dataclasses import replace
from pathlib import Path

from finalfigure import guides
from finalfigure.fonts import FaceSet
from finalfigure.geom import Document, Group, Pos, Rect
from finalfigure.geom import Path as Shape
from finalfigure.images import read_image
from finalfigure.ink import glyph_run_ink
from finalfigure.spec.builder import FigureBuilder
from finalfigure.spec.datasource import _resolve_under_root
from finalfigure.spec.nodes import Figure, ImagePanel, linear
from finalfigure.theme import ResolvedTheme, hex_rgb

_INSET_PT = 6.0
_BAR_PT = 2.0
_WEIGHT = 600


def place_image(fig: Figure, theme: ResolvedTheme, faces: FaceSet, root: Path) -> tuple[Figure, Group, Group]:
    """The figure as a plot over the picture, the picture, and what is written on it. The
    picture is shown whole and in proportion, from the top left of its space."""
    spec = fig.layout
    assert isinstance(spec, ImagePanel)
    if extra := sorted(set(fig.scales) - {"color"}):
        raise ValueError(f"the {extra[0]} axis of an image counts its pixels; remove its scale")
    data = _resolve_under_root(root, spec.path, label="Image").read_bytes()
    if hashlib.sha256(data).hexdigest() != spec.sha256.lower():
        raise ValueError(f"image {spec.path!r} has changed since this figure was made; run its script again")
    image = read_image(data)
    left, right, top, bottom = spec.margins_pt
    width, height = fig.size.width_pt(), fig.size.height_pt()
    scale = min((width - left - right) / image.cols, (height - top - bottom) / image.rows)
    if scale <= 0:
        raise ValueError("the image margins leave no room for the image")
    box = Rect(left, top, image.cols * scale, image.rows * scale)
    plot = (
        FigureBuilder._wrap(fig)
        .scale(x=linear(domain=[0, image.cols], ticks=[]), y=linear(domain=[image.rows, 0], ticks=[]))
        .frame(left, width - left - box.w, top, height - top - box.h)
        .guide(axis="none").guide(grid="none")
        .spec()
    )
    picture = Group("panel", "image", ((Pos(box.x, box.y), replace(image, w=box.w, h=box.h)),))
    return plot, picture, _writing(spec, box, scale, theme, faces)


def _writing(spec: ImagePanel, box: Rect, scale: float, theme: ResolvedTheme, faces: FaceSet) -> Group:
    """The label at the top left, and the scale bar at the bottom right."""
    ink, size = hex_rgb(spec.ink), theme.label_size_pt
    weight = _WEIGHT if _WEIGHT in faces.weights() else 400
    items = []

    def write(text: str, x: float, y: float, align: str, *, below: bool) -> None:
        at, run = guides.place_text(faces.at(weight), text, size, ink, x=x, y=y, align=align, weight=weight)
        drop = -glyph_run_ink(run, faces.at(weight)).y0 if below else 0.0
        items.append((Pos(at.x, at.y + drop), run))

    if spec.label:
        write(spec.label, box.x + _INSET_PT, box.y + _INSET_PT, "left", below=True)
    if spec.scale_bar is not None:
        assert spec.pixel_size is not None
        length = spec.scale_bar / spec.pixel_size * scale
        if length > box.w - 2 * _INSET_PT:
            raise ValueError(f"a {spec.scale_bar:g} {spec.unit} scale bar is longer than the image is wide")
        x, y = box.x + box.w - _INSET_PT, box.y + box.h - _INSET_PT
        items.append((Pos(x - length, y - _BAR_PT), Shape(
            ("M", "L", "L", "L", "Z"), (0.0, 0.0, length, 0.0, length, _BAR_PT, 0.0, _BAR_PT), fill=ink)))
        write(f"{spec.scale_bar:g} {spec.unit}", x - length / 2.0, y - _BAR_PT - 3.0, "center", below=False)
    return Group("annotation", "image-writing", tuple(items))


def around(doc: Document, picture: Group, writing: Group) -> Document:
    origin = Pos(0.0, 0.0)
    return replace(doc, root=replace(doc.root, items=((origin, picture), *doc.root.items, (origin, writing))))
