"""Read an SVG this package exported back into a resolved drawing.

The drawing is exported again and compared with the file, so anything the reader would
drop or change is an error.
"""

from __future__ import annotations

import base64
import re
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path as FilePath

from finalfigure.export import FontSource
from finalfigure.export.svg import link_name, render_svg, svg_text
from finalfigure.fonts import inter_faces, inter_static
from finalfigure.geom import (
    RGB,
    Document,
    GlyphRun,
    Group,
    Item,
    Markers,
    Path,
    Pos,
    Rect,
    Stroke,
    Symbol,
    Transform,
    _glyph_runs,
)
from finalfigure.images import read_image
from finalfigure.text import glyph_svg_path, shape

_NS = "{http://www.w3.org/2000/svg}"
_LINK = "{http://www.w3.org/1999/xlink}href"
_ORIGIN = Pos(0.0, 0.0)
# The page and embedded fonts, exactly as the exporter writes them.
_OPENING = re.compile(
    r'<svg xmlns="http://www\.w3\.org/2000/svg" width="[\d.]+pt" height="[\d.]+pt" viewBox="0 0 [\d.]+ [\d.]+">'
)
_FONTS = re.compile(
    r'<style>(@font-face\{font-family:"Inter";font-style:normal;font-weight:\d+;'
    r'src:url\((data:font/woff2;base64,[A-Za-z0-9+/=]+|"inter(-\d+)?-subset\.woff2")\) format\("woff2"\);\})+</style>'
)
# The shape digest in a marker's name; files written before it was added have none.
_DIGEST = re.compile(r"--ff[0-9a-f]{8}\b")
_EMBEDDED = re.compile(r"font-weight:(\d+);src:url\(data:font/woff2;base64,([A-Za-z0-9+/=]+)\)")
# Marker names could hold spaces before links to them were made safe.
_MARKER_NAME = re.compile(r'(?<=<symbol id=")[^"]+|(?<=<use href="#)[^"]+|(?<=<g data-symbol=")[^"]+')
_SPAN = r"<tspan[^>]*>[^<]*</tspan>"
_ACCENTED = re.compile(rf'(<text [^>]*>)((?:{_SPAN})+)</text>((?:<text [^>]* data-accent="\d+">{_SPAN}</text>)+)')
_POINTS = {"M": 2, "L": 2, "C": 6, "Z": 0}


def _numbers(text: str) -> tuple[float, ...]:
    return tuple(float(v) for v in re.split(r"[ ,]+", text.strip()) if v)


def _rgb(text: str) -> RGB:
    match = re.fullmatch(r"rgb\((\d+),(\d+),(\d+)\)", text)
    if match is None:
        raise ValueError(f"color {text!r} is not one this package writes")
    return RGB(*(int(v) / 255 for v in match.groups()))


def _optional(el: ET.Element, name: str) -> float | None:
    value = el.get(name)
    return None if value is None else float(value)


def _path(el: ET.Element) -> Path:
    verbs: list[str] = []
    points: list[float] = []
    for verb, numbers in re.findall(r"([A-Za-z])([^A-Za-z]*)", el.get("d", "")):
        values = _numbers(numbers)
        if len(values) != _POINTS.get(verb):
            raise ValueError(f"path step {verb + numbers!r} is not one this package writes")
        verbs.append(verb)
        points += values
    stroke = None
    if "stroke" in el.attrib:
        stroke = Stroke(
            _rgb(el.attrib["stroke"]), float(el.attrib["stroke-width"]),
            _numbers(el.get("stroke-dasharray", "")), _optional(el, "stroke-opacity"),
        )
    fill = el.get("fill", "none")
    return Path(
        tuple(verbs), tuple(points), None if fill == "none" else _rgb(fill), stroke, _optional(el, "fill-opacity"),
    )


def _glyph_run(el: ET.Element) -> tuple[Pos, GlyphRun]:
    if el.get("font-family") != "Inter":
        raise ValueError(f"text in {el.get('font-family')!r}; only packaged Inter can be read back")
    text, weight = el.attrib["data-text"], int(el.get("font-weight", 400))
    spans = [(span.text or "", float(span.attrib["x"]), float(span.attrib["y"])) for span in el]
    # The file has each glyph's characters and position. Shaping supplies which glyph it is.
    font = inter_static(weight)
    for features in (None, {"kern": True, "liga": False}):
        run = shape(font, text, features)
        data = text.encode()
        drawn = [
            (gid, span) for (gid, _, _), span in zip(run.glyphs, run.byte_ranges, strict=True) if span[0] < span[1]
        ]
        if [svg_text(font, gid, data[a:b].decode()) for gid, (a, b) in drawn] == [chars for chars, _, _ in spans]:
            break
    else:
        raise ValueError(f"text {text!r} does not match the packaged font")
    # The run sits at its first glyph, and its glyphs are placed from there.
    at = Pos(*spans[0][1:]) if spans else _ORIGIN
    return at, GlyphRun(
        "inter", float(el.attrib["font-size"]),
        tuple((gid, x - at.x, y - at.y) for (gid, _), (_, x, y) in zip(drawn, spans, strict=True)),
        text, tuple(span for _, span in drawn), _rgb(el.attrib["fill"]), weight, el.get("data-key"),
    )


def _markers(el: ET.Element) -> Markers:
    keys = tuple(use.attrib["data-key"] for use in el if "data-key" in use.attrib)
    return Markers(
        # The full name. Two figures on one page can share the short one in data-symbol.
        el[0].attrib["href"].removeprefix("#") if len(el) else el.attrib["data-symbol"],
        tuple((float(use.attrib["x"]), float(use.attrib["y"])) for use in el),
        keys=keys or None,
        opacity=next((float(e.attrib["opacity"]) for e in (el, *el) if "opacity" in e.attrib), None),
    )


def _item(el: ET.Element, clips: dict[str, Rect]) -> tuple[Pos, Item]:
    tag = el.tag.removeprefix(_NS)
    if tag == "path":
        return _ORIGIN, _path(el)
    if tag == "text":
        return _glyph_run(el)
    if tag == "image":
        x, y, w, h = (float(el.attrib[name]) for name in ("x", "y", "width", "height"))
        picture = read_image(base64.b64decode(el.attrib[_LINK].partition(",")[2]))
        return Pos(x, y), replace(picture, w=w, h=h)
    if tag == "g" and "data-symbol" in el.attrib:
        return _ORIGIN, _markers(el)
    if tag == "g" and "data-role" in el.attrib:
        matrix = el.get("transform")
        clip = el.get("clip-path")
        return _ORIGIN, Group(
            el.attrib["data-role"], el.attrib["data-id"], tuple(_item(child, clips) for child in el),
            Transform(*_numbers(matrix.removeprefix("matrix(").removesuffix(")"))) if matrix else Transform(),
            clips[clip.removeprefix("url(#").removesuffix(")")] if clip else None,
        )
    raise ValueError(f"<{tag}> is not something this package writes")


def _drawn(svg: str) -> str:
    """The SVG without its embedded fonts, page size and marker digests, and with numbers
    written one way."""
    opening = _OPENING.match(svg)
    if opening is None:
        raise ValueError("its opening tag is not one this package writes")
    body = _FONTS.sub("", svg[opening.end() :], count=1)
    body = _MARKER_NAME.sub(lambda name: link_name(name[0]), _DIGEST.sub("", body))
    return re.sub(r"\d+\.\d+", lambda number: f"{float(number[0]):.3f}", body).strip()


def _join_accents(svg: str) -> str:
    """Put each accent that was written on its own back into the text before it. Older files
    have it there."""
    def join(text: re.Match[str]) -> str:
        spans = re.findall(_SPAN, text[2])
        for index, accent in re.findall(rf'data-accent="(\d+)">({_SPAN})', text[3]):
            spans.insert(int(index), accent)
        return f"{text[1]}{''.join(spans)}</text>"
    return _ACCENTED.sub(join, svg)


def _check_embedded_fonts(root: Group, svg: str) -> None:
    """Refuse a figure's own font that is also called Inter and has other shapes."""
    faces: dict[int, list[bytes]] = {}  # a weight has one cut-down font per kind of text
    for weight, data in _EMBEDDED.findall(svg):
        faces.setdefault(int(weight), []).append(base64.b64decode(data))
    for weight, gid in {(run.weight, gid) for run in _glyph_runs(root) for gid, _, _ in run.glyphs}:
        embedded = {glyph_svg_path(face, gid) for face in faces.get(weight, ())}
        if embedded and glyph_svg_path(inter_static(weight), gid) not in embedded:
            raise ValueError("its font named 'Inter' is not the packaged Inter, the only one that can be read back")


def _at_printed_size(doc: Document, svg: ET.Element) -> Document:
    width, height = (float(svg.attrib[name].removesuffix("pt")) for name in ("width", "height"))
    scale = width / doc.width_pt
    if abs(height - doc.height_pt * scale) > 0.01:
        raise ValueError("its page size and drawing have different proportions")
    if scale == 1.0:
        return doc
    root = doc.root
    t = root.transform
    scaled = Transform(*(value * scale for value in (t.a, t.b, t.c, t.d, t.e, t.f)))
    return replace(doc, width_pt=width, height_pt=height, root=replace(root, transform=scaled))


def read_svg(path: str | FilePath) -> Document:
    """The drawing in an SVG that ``savefig`` or ``to_svg`` wrote, at its printed size."""
    text = FilePath(path).read_text(encoding="utf-8")
    clips: dict[str, Rect] = {}
    symbols: list[Symbol] = []
    drawn: list[Item] = []
    try:
        text = _join_accents(text)
        svg = ET.fromstring(text)
        for el in svg:
            tag = el.tag.removeprefix(_NS)
            if tag == "defs":
                for entry in el:
                    (shape_el,) = entry
                    if entry.tag == f"{_NS}clipPath":
                        clips[entry.attrib["id"]] = Rect(*(float(shape_el.attrib[k]) for k in ("x", "y", "width", "height")))
                    else:
                        symbols.append(Symbol(entry.attrib["id"], _path(shape_el)))
            elif tag != "style":
                drawn.append(_item(el, clips)[1])
        if len(drawn) != 1 or not isinstance(root := drawn[0], Group):
            raise ValueError("it does not hold exactly one drawing")
        _, _, width, height = _numbers(svg.attrib["viewBox"])
        doc = Document(width, height, root, tuple(symbols))
        inter = inter_faces()
        fonts = {("inter", w): FontSource(inter.at(w), "Inter", inter.ps_name(w)) for w in inter.weights()}
        if _drawn(_join_accents(render_svg(doc, fonts, embed_fonts=False))) != _drawn(text):
            raise ValueError("reading it would lose or change something")
        _check_embedded_fonts(root, text)
        return _at_printed_size(doc, svg)
    except (ValueError, KeyError, ET.ParseError) as error:
        raise ValueError(f"{path} was not exported by finalfigure as it stands: {error}") from error
