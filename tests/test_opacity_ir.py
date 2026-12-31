"""Opacity on strokes and markers reaches both exporters."""


import finalfigure as ff
from finalfigure.geom import (
    Document,
    Group,
    Markers,
    Path as IRPath,
    Pos,
    RGB,
    Stroke,
    Symbol,
)


def _svg(root: Group, symbols=()) -> str:
    doc = Document(width_pt=100.0, height_pt=100.0, root=root, symbols=symbols)
    return ff.to_svg(doc)


def test_svg_marker_href_escapes_xml_special_characters():
    sym = Symbol(id="dot&ring", path=IRPath(
        verbs=("M", "L", "L", "Z"), points=(0.0, 0.0, 2.0, 0.0, 2.0, 2.0),
        fill=RGB(0.0, 0.0, 0.0)))
    mk = Markers(symbol_id="dot&ring", positions=((5.0, 5.0),))
    root = Group(role="mark", id="m", items=((Pos(0.0, 0.0), mk),))
    svg = _svg(root, symbols=(sym,))

    assert 'href="#dot&amp;ring--ff' in svg
    assert 'id="dot&amp;ring--ff' in svg



def _pdf(root: Group, symbols=()) -> bytes:
    doc = Document(width_pt=100.0, height_pt=100.0, root=root, symbols=symbols)
    return ff.to_pdf(doc)


def test_pdf_stroke_opacity_deterministic_and_has_extgstate():
    s = Stroke(color=RGB(0.1, 0.2, 0.3), width=3.0, opacity=0.14)
    p = IRPath(verbs=("M", "L"), points=(0.0, 0.0, 10.0, 0.0), stroke=s)
    root = Group(role="mark", id="m", items=((Pos(0.0, 0.0), p),))
    a = _pdf(root)
    b = _pdf(root)
    assert a == b  # same-run determinism
    assert b"ExtGState" in a and b"/CA" in a


def test_pdf_marker_opacity_multiplies_into_symbol_alpha():
    # A symbol path with fill_opacity 0.5 under a marker with opacity 0.5 -> the
    # effective fill alpha is 0.25 (multiplicative).
    sym = Symbol(id="dot", path=IRPath(
        verbs=("M", "L", "L", "Z"), points=(0.0, 0.0, 2.0, 0.0, 2.0, 2.0),
        fill=RGB(0.0, 0.0, 0.0), fill_opacity=0.5))
    mk = Markers(symbol_id="dot", positions=((5.0, 5.0),), opacity=0.5)
    root = Group(role="mark", id="m", items=((Pos(0.0, 0.0), mk),))
    assert b"/ca 0.25" in _pdf(root, symbols=(sym,))
