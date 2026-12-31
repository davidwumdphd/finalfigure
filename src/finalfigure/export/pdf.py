"""Write a finished drawing as a PDF. Nothing is measured here. One transform for the page
turns y down into the PDF's y up.
"""

import io
from dataclasses import dataclass, field

import pydyf

from finalfigure.export import FontKey, Fonts, FontSource, print_size, runs_by_font
from finalfigure.export.pdfwriter import EmbeddedFont, embed_font, embed_image, glyph_text, tj_array_from_positions
from finalfigure.geom import Document, GlyphRun, Group, Image, Markers, Path, Symbol, Transform
from finalfigure.ink import MITER_LIMIT

__all__ = ["FontSource", "render_pdf"]

_CURVE = {"M": pydyf.Stream.move_to, "L": pydyf.Stream.line_to, "C": pydyf.Stream.curve_to}


@dataclass
class _Writer:
    """One page's drawing commands, and what its resources must hold."""

    stream: pydyf.Stream
    fonts: dict[FontKey, tuple[str, EmbeddedFont]]
    symbols: dict[str, Symbol]
    # A (fill, stroke) pair of opacities -> the name of the state that sets it.
    alphas: dict[tuple[float, float], str] = field(default_factory=dict)
    images: dict[bytes, Image] = field(default_factory=dict)

    def group(self, group: Group, ox: float, oy: float) -> None:
        stream, t = self.stream, group.transform
        clip = group.clip if group.items else None
        scoped = t != Transform() or clip is not None
        if scoped:
            stream.push_state()
        if t != Transform():
            # The group's own position is outside its transform, so it joins the shift.
            stream.set_matrix(t.a, t.b, t.c, t.d, t.e + ox, t.f + oy)
            ox = oy = 0.0
        if clip is not None:
            stream.rectangle(ox + clip.x, oy + clip.y, clip.w, clip.h)
            stream.clip()
            stream.end()
        write = {Group: self.group, GlyphRun: self.text, Path: self.path, Markers: self.markers,
                 Image: self.image}
        for pos, item in group.items:
            write[type(item)](item, ox + pos.x, oy + pos.y)
        if scoped:
            stream.pop_state()

    def image(self, image: Image, ox: float, oy: float) -> None:
        self.images.setdefault(image.data, image)
        self.stream.push_state()
        # The page is flipped top to bottom, so the picture is flipped back.
        self.stream.set_matrix(image.w, 0, 0, -image.h, ox, oy + image.h)
        self.stream.draw_x_object(f"I{list(self.images).index(image.data)}")
        self.stream.pop_state()

    def markers(self, markers: Markers, ox: float, oy: float) -> None:
        path = self.symbols[markers.symbol_id].path
        opacity = 1.0 if markers.opacity is None else markers.opacity
        for x, y in markers.positions:
            self.path(path, ox + x, oy + y, opacity)

    def path(self, path: Path, ox: float, oy: float, opacity: float = 1.0) -> None:
        """``opacity`` is that of the enclosing marker. It multiplies the path's own, which
        would replace one set around it."""
        stream, fill, stroke = self.stream, path.fill, path.stroke
        if stroke and stroke.width == 0:
            stroke = None  # PDF would draw the thinnest line the printer can
        if not fill and not stroke:
            return
        numbers = iter(path.points)
        stream.push_state()
        for verb in path.verbs:
            if verb == "Z":
                stream.close()
                continue
            at = [offset + next(numbers) for _ in range(3 if verb == "C" else 1) for offset in (ox, oy)]
            _CURVE[verb](stream, *at)
        if fill:
            stream.set_color_rgb(fill.r, fill.g, fill.b)
        if stroke:
            stream.set_color_rgb(stroke.color.r, stroke.color.g, stroke.color.b, stroke=True)
            stream.set_line_width(stroke.width)
            if stroke.dash:
                stream.set_dash(list(stroke.dash), 0)
        fill_opacity = path.fill_opacity if fill else None
        stroke_opacity = stroke.opacity if stroke else None
        if fill_opacity is not None or stroke_opacity is not None or opacity != 1.0:
            # One state sets both, so a fill cannot inherit an earlier stroke's.
            pair = (
                (1.0 if fill_opacity is None else fill_opacity) * (opacity if fill else 1.0),
                (1.0 if stroke_opacity is None else stroke_opacity) * (opacity if stroke else 1.0),
            )
            stream.set_state(self.alphas.setdefault(pair, f"GS{len(self.alphas)}"))
        if fill and stroke:
            stream.fill_and_stroke()
        elif fill:
            stream.fill()
        elif stroke:
            stream.stroke()
        stream.pop_state()

    def text(self, run: GlyphRun, ox: float, oy: float) -> None:
        name, font = self.fonts[run.font_id, run.weight]
        # One font name per glyph, when some need a table of their own to copy as typed.
        names = tuple(
            f"A{alias.number}" if (alias := font.aliases.get(pair)) else name
            for pair in glyph_text(run)
        ) if font.aliases else ()
        self.stream.begin_text()
        self.stream.set_color_rgb(run.fill.r, run.fill.g, run.fill.b)
        self.stream.set_font_size(names[0] if names else name, run.size)
        # The page is flipped top to bottom, so letters are flipped back.
        self.stream.set_text_matrix(1, 0, 0, -1, ox, oy)
        self.stream.stream.append(tj_array_from_positions(run.glyphs, run.size, font.widths, names).encode())
        self.stream.end_text()


def render_pdf(doc: Document, fonts: Fonts, *, width_pt: float | None = None) -> bytes:
    """The drawing as a one-page PDF of its printed size, with ``fonts`` for its text."""
    width, height = print_size(doc, width_pt)
    scale = width / doc.width_pt if width_pt is not None else 1
    pdf = pydyf.PDF()
    embedded = {
        key: (f"F{i}", embed_font(pdf, fonts[key].font_bytes, fonts[key].ps_name, runs))
        for i, (key, runs) in enumerate(runs_by_font(doc).items())
    }
    writer = _Writer(pydyf.Stream(compress=False), embedded, {s.id: s for s in doc.symbols})
    writer.stream.set_matrix(scale, 0, 0, -scale, 0, height)
    # A sharp corner is cut off at the same point as in SVG; PDF's own limit is 10.
    writer.stream.set_miter_limit(MITER_LIMIT)
    writer.group(doc.root, 0.0, 0.0)
    pdf.add_object(writer.stream)

    font_dict = pydyf.Dictionary({name: font.reference for name, font in embedded.values()})
    for _, font in embedded.values():
        for alias in font.aliases.values():
            font_dict[f"A{alias.number}"] = alias.reference
    resources: dict[str, object] = {"Font": font_dict}
    if writer.alphas:
        states = pydyf.Dictionary()
        for (fill, stroke), name in writer.alphas.items():
            state = pydyf.Dictionary({"Type": "/ExtGState", "ca": fill, "CA": stroke})
            pdf.add_object(state)
            states[name] = state.reference
        resources["ExtGState"] = states
    if writer.images:
        resources["XObject"] = pydyf.Dictionary(
            {f"I{i}": embed_image(pdf, image) for i, image in enumerate(writer.images.values())})
    pdf.add_page(pydyf.Dictionary({
        "Type": "/Page",
        "Parent": pdf.pages.reference,
        "MediaBox": pydyf.Array([0, 0, width, height]),
        "Contents": writer.stream.reference,
        "Resources": pydyf.Dictionary(resources),
    }))

    buf = io.BytesIO()
    pdf.write(buf)
    return buf.getvalue()
