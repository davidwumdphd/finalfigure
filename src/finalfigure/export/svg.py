"""Write a finished drawing as SVG: real text with a position per glyph, and the fonts cut to
the glyphs used. Nothing is measured here.
"""

import base64
import hashlib
import io
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from xml.sax.saxutils import escape, quoteattr

from fontTools.ttLib import TTFont

from finalfigure.export import Fonts, FontSource, print_size, runs_by_font
from finalfigure.geom import RGB, Document, Group, GlyphRun, Image, Markers, Path, Stroke, Transform
from finalfigure.export.pdfwriter import font_bytes_of, glyph_text, subset_font
from finalfigure.spec.nodes import XML_TEXT
from finalfigure.text import font_metrics, glyph_svg_path


def _xml_safe(value: str, *, label: str) -> str:
    """Reject characters XML 1.0 cannot represent before emitting an SVG."""
    allowed = re.match(XML_TEXT, value).end()
    if allowed < len(value):
        raise ValueError(
            f"{label} contains character U+{ord(value[allowed]):04X}, which is not permitted in XML 1.0")
    return value


def link_name(name: str) -> str:
    """``name`` without what a link to it would lose: spaces, and ``%41`` read as ``A``.
    A shape digest from an earlier export goes too, because each export adds its own."""
    return re.sub(r"[ \t\r\n]|%(?=[0-9A-Fa-f]{2})", "_", re.sub(r"--ff[0-9a-f]{8}$", "", name))


def _rgb(c: RGB) -> str:
    return f"rgb({round(c.r * 255)},{round(c.g * 255)},{round(c.b * 255)})"


def _num(v: float) -> str:
    """The number with up to 3 decimals. ``:g`` keeps only six digits, too few above 1000."""
    out = round(v, 3)
    if out == 0.0:
        out = 0.0
    if out == int(out):
        return str(int(out))
    return f"{out:.3f}".rstrip("0")


def svg_text(font_bytes: bytes, gid: int, chars: str) -> str:
    """The characters to write for one glyph. When the font joined several typed
    characters into one glyph (-> into an arrow, or a letter and its accent), a viewer
    can only draw that glyph from its own single character."""
    if len(chars) < 2:
        return chars
    return _own_characters(font_bytes).get(gid, chars)


@lru_cache(maxsize=16)
def _own_characters(font_bytes: bytes) -> dict[int, str]:
    """Glyph id -> the character that names it, for each glyph and its capital-height form."""
    tt = TTFont(io.BytesIO(font_bytes), recalcTimestamp=False)
    cmap = sorted(tt.getBestCmap().items(), reverse=True)
    named = {name: chr(cp) for cp, name in cmap if not 0xE000 <= cp <= 0xF8FF}
    return {
        gid: named[base] for gid, name in enumerate(tt.getGlyphOrder())
        if (base := name.removesuffix(".case")) in named
    }


def _font_face(font: FontSource, weight: int, runs: list[GlyphRun]) -> str:
    """The CSS rule that holds ``font``, cut down to the glyphs of ``runs``."""
    drawn: dict[int, set[int]] = {}  # each character written -> the glyphs it draws alone
    for run in runs:
        for gid, chars in glyph_text(run):
            chars = svg_text(font.font_bytes, gid, chars)
            for char in chars:
                drawn.setdefault(ord(char), set()).update({gid} if len(chars) == 1 else ())
    tt = subset_font(font.font_bytes, {gid for run in runs for gid, _, _ in run.glyphs})
    # Saving straight from the cut-down font packs some outlines differently, which would
    # change the bytes of every SVG that has a minus sign.
    tt = TTFont(io.BytesIO(font_bytes_of(tt)), recalcTimestamp=False)
    order = tt.getGlyphOrder()
    # Next to capitals, Inter swaps in a taller parenthesis. A browser would not find that
    # one and would use a system font. Characters that already have a glyph keep it.
    for table in tt["cmap"].tables:
        if table.isUnicode():
            for codepoint, gids in drawn.items():
                if gids:
                    table.cmap.setdefault(codepoint, order[min(gids)])
    unmapped = sorted(drawn.keys() - (tt.getBestCmap() or {}).keys())
    if unmapped:
        shown = ", ".join(f"{chr(cp)!r} (U+{cp:04X})" for cp in unmapped[:8])
        raise ValueError(
            f"SVG export cannot embed a glyph for {shown}: the font draws it only joined to "
            "other characters, so a viewer would show it in a system font"
        )
    tt.flavor = "woff2"
    b64 = base64.b64encode(font_bytes_of(tt)).decode("ascii")
    return (
        f'@font-face{{font-family:"{font.family}";font-style:normal;font-weight:{weight};'
        f'src:url(data:font/woff2;base64,{b64}) format("woff2");}}'
    )


def _review_attrs(run: GlyphRun) -> str:
    """The marks that let the review page move this label, if it has a saved position."""
    values = (run.key, run.anchor_x, run.anchor_y, run.drag_dx, run.drag_dy)
    if None in values:
        return ""
    key, *numbers = values
    attrs = [("child-id", run.child_id, "SVG child id"),
             ("annotation-id", run.annotation_id, "SVG annotation id"),
             ("item-key", key, "SVG annotation item key")]
    out = [f"data-ff-{name}={quoteattr(_xml_safe(value, label=label))}"
           for name, value, label in attrs if value is not None]
    out += [f'data-ff-{name}="{_num(value)}"'
            for name, value in zip(("anchor-x", "anchor-y", "dx", "dy"), numbers)]
    if run.translatable:
        out.append('data-ff-editable="translate"')
    return " " + " ".join(out)


def _path_d(path: Path, ox: float, oy: float) -> str:
    d: list[str] = []
    numbers = iter(path.points)
    for verb in path.verbs:
        pairs = [f"{_num(ox + next(numbers))} {_num(oy + next(numbers))}"
                 for _ in range({"M": 1, "L": 1, "C": 3, "Z": 0}[verb])]
        d.append(verb + " ".join(pairs))
    return " ".join(d)


def _paint_attrs(fill: RGB | None, stroke: Stroke | None,
                 fill_opacity: float | None = None) -> str:
    parts: list[str] = []
    parts.append(f'fill="{_rgb(fill)}"' if fill is not None else 'fill="none"')
    if fill is not None and fill_opacity is not None:
        parts.append(f'fill-opacity="{_num(fill_opacity)}"')
    if stroke is not None:
        parts.append(f'stroke="{_rgb(stroke.color)}"')
        parts.append(f'stroke-width="{_num(stroke.width)}"')
        if stroke.dash:
            parts.append(
                f'stroke-dasharray="{",".join(_num(v) for v in stroke.dash)}"'
            )
        if stroke.opacity is not None:
            parts.append(f'stroke-opacity="{_num(stroke.opacity)}"')
    return " ".join(parts)


def _path_svg(path: Path, ox: float, oy: float) -> str:
    return (f'<path d="{_path_d(path, ox, oy)}" '
            f'{_paint_attrs(path.fill, path.stroke, path.fill_opacity)}/>')


def _image_svg(image: Image, ox: float, oy: float) -> str:
    # Older editors only read the xlink form of a link.
    return (f'<image x="{_num(ox)}" y="{_num(oy)}" width="{_num(image.w)}" height="{_num(image.h)}" '
            f'preserveAspectRatio="none" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'xlink:href="data:image/{image.format};base64,{base64.b64encode(image.data).decode("ascii")}"/>')


@dataclass
class _Writer:
    """One export: the fonts it draws with, and what its definitions must hold."""

    fonts: Fonts
    symbol_names: dict[str, str]
    outline_text: bool
    include_review_metadata: bool
    clips: dict[str, str] = field(default_factory=dict)

    def group(self, group: Group, ox: float, oy: float) -> str:
        attrs = [
            f"data-role={quoteattr(_xml_safe(group.role, label='SVG group role'))}",
            f"data-id={quoteattr(_xml_safe(group.id, label='SVG group id'))}",
        ]
        t = group.transform
        if t != Transform():
            # The group's own position is outside its transform, so it joins the shift.
            attrs.append(
                f'transform="matrix({_num(t.a)} {_num(t.b)} {_num(t.c)} '
                f'{_num(t.d)} {_num(t.e + ox)} {_num(t.f + oy)})"'
            )
            ox = oy = 0.0
        if group.items and (r := group.clip) is not None:
            x, y, w, h = map(_num, (ox + r.x, oy + r.y, r.w, r.h))
            key = f"ff-clip-{x}-{y}-{w}-{h}"
            self.clips[key] = (f'<clipPath id="{key}"><rect x="{x}" y="{y}" '
                               f'width="{w}" height="{h}"/></clipPath>')
            attrs.append(f'clip-path="url(#{key})"')
        write = {
            Group: self.group, Path: _path_svg, Image: _image_svg, Markers: self.markers,
            GlyphRun: self.outlined_text if self.outline_text else self.text,
        }
        body = "".join(write[type(item)](item, ox + pos.x, oy + pos.y) for pos, item in group.items)
        return f"<g {' '.join(attrs)}>{body}</g>"

    def text(self, run: GlyphRun, ox: float, oy: float) -> str:
        font = self.fonts[run.font_id, run.weight]
        family = _xml_safe(font.family, label="SVG font family")
        text = _xml_safe(run.text, label="SVG text")
        weight_attr = f'font-weight="{run.weight}" ' if run.weight != 400 else ""
        style = (f'font-family={quoteattr(family)} font-size="{_num(run.size)}" '
                 f'{weight_attr}fill="{_rgb(run.fill)}"')
        spans: list[str] = []
        accents: list[str] = []
        for (gid, gx, gy), (_, frag) in zip(run.glyphs, glyph_text(run)):
            if not frag:
                continue
            frag = svg_text(font.font_bytes, gid, frag)
            span = f'<tspan x="{_num(ox + gx)}" y="{_num(oy + gy)}">{escape(frag)}</tspan>'
            if spans and unicodedata.combining(frag[0]):
                # A browser ignores the x of an accent that shares a text with its letter.
                accents.append(f'<text {style} data-accent="{len(spans) + len(accents)}">{span}</text>')
            else:
                spans.append(span)
        key_attr = (
            f" data-key={quoteattr(_xml_safe(run.key, label='SVG text key'))}"
            if run.key is not None
            else ""
        )
        review_attr = _review_attrs(run) if self.include_review_metadata else ""
        letters = f'<text {style} data-text={quoteattr(text)}{key_attr}'
        if review_attr and accents:  # dragged as one
            return f'<g{review_attr}>{letters}>{"".join(spans)}</text>{"".join(accents)}</g>'
        return f'{letters}{review_attr}>{"".join(spans)}</text>{"".join(accents)}'

    def outlined_text(self, run: GlyphRun, ox: float, oy: float) -> str:
        font_bytes = self.fonts[run.font_id, run.weight].font_bytes
        scale = run.size / font_metrics(font_bytes).upem
        paths = [
            f'<path d="{commands}" '
            f'transform="translate({_num(ox + gx)} {_num(oy + gy)}) '
            f'scale({scale:.12g} {-scale:.12g})"/>'
            for gid, gx, gy in run.glyphs if (commands := glyph_svg_path(font_bytes, gid))
        ]
        text = _xml_safe(run.text, label="SVG outline text")
        return f'<g fill="{_rgb(run.fill)}" data-text={quoteattr(text)}>{"".join(paths)}</g>'

    def markers(self, markers: Markers, ox: float, oy: float) -> str:
        symbol_id = link_name(_xml_safe(markers.symbol_id, label="SVG marker symbol id"))
        opacity = "" if markers.opacity is None else f' opacity="{_num(markers.opacity)}"'
        # Keep singleton markup stable. A shared group would flatten overlapping points.
        group_opacity = opacity if len(markers.positions) <= 1 else ""
        use_opacity = "" if group_opacity else opacity
        href = quoteattr(f"#{self.symbol_names[markers.symbol_id]}")
        uses: list[str] = []
        for i, (x, y) in enumerate(markers.positions):
            attrs = ""
            if markers.keys is not None:
                key = _xml_safe(markers.keys[i], label="SVG marker key")
                attrs = f' data-role="mark" data-key={quoteattr(key)}'
            uses.append(f'<use href={href} x="{_num(ox + x)}" y="{_num(oy + y)}"{attrs}{use_opacity}/>')
        return f'<g data-symbol={quoteattr(symbol_id)}{group_opacity}>' + "".join(uses) + "</g>"


def render_svg(
    doc: Document,
    fonts: Fonts,
    *,
    width_pt: float | None = None,
    embed_fonts: bool = True,
    include_review_metadata: bool = False,
    pixels: tuple[int, int] | None = None,
) -> str:
    """The drawing as an SVG of its printed size, with ``fonts`` for its text. For making a PNG
    of ``pixels``, the letters are drawn as shapes, and the drawing fills that size exactly."""
    outline_text = pixels is not None
    style = ""
    if embed_fonts and not outline_text:
        faces = "".join(_font_face(fonts[key], key[1], runs) for key, runs in runs_by_font(doc).items()
                        if any(run.glyphs for run in runs))
        style = f"<style>{faces}</style>" if faces else ""

    symbol_names: dict[str, str] = {}
    definitions = []
    for symbol in doc.symbols:
        shape = _path_svg(symbol.path, 0.0, 0.0)
        # Several figures on one web page share their marker names, so each carries a
        # digest of the shape: the same name always means the same drawing.
        digest = hashlib.sha256(shape.encode()).hexdigest()[:8]
        name = f"{link_name(_xml_safe(symbol.id, label='SVG symbol id'))}--ff{digest}"
        symbol_names[symbol.id] = name
        definitions.append(f'<symbol id={quoteattr(name)} overflow="visible">{shape}</symbol>')

    writer = _Writer(fonts, symbol_names, outline_text, include_review_metadata)
    body = writer.group(doc.root, 0.0, 0.0)
    definitions += writer.clips.values()
    defs = f"<defs>{''.join(definitions)}</defs>" if definitions else ""
    width, height = print_size(doc, width_pt)
    size = f'width="{_num(width)}pt" height="{_num(height)}pt"'
    if pixels:
        size = f'width="{pixels[0]}" height="{pixels[1]}" preserveAspectRatio="none"'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'{size} '
        f'viewBox="0 0 {_num(doc.width_pt)} {_num(doc.height_pt)}">'
        f"{style}{defs}{body}</svg>"
    )
