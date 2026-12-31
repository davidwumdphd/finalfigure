"""Optional deterministic PNG replay through an outlined intermediate SVG."""

from __future__ import annotations

import math
import struct
import zlib
from importlib import import_module
from numbers import Real
from types import ModuleType

from finalfigure.export import Fonts
from finalfigure.export.svg import render_svg
from finalfigure.geom import Document

_DEFAULT_DPI = 144.0
_MAX_DIMENSION_PX = 32_768
_MAX_PIXELS = 100_000_000
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _load_resvg() -> ModuleType:
    try:
        return import_module("resvg_py")
    except ModuleNotFoundError as exc:
        if exc.name != "resvg_py":
            raise
        raise RuntimeError(
            "PNG export requires the optional 'png' dependency; install it with "
            "uv pip install \"finalfigure[png]\""
        ) from exc


def _pixel_dimensions(doc: Document, dpi: float) -> tuple[int, int]:
    if isinstance(dpi, bool) or not isinstance(dpi, Real):
        raise ValueError(f"PNG dpi must be a positive finite number, got {dpi!r}")
    value = float(dpi)
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError(f"PNG dpi must be a positive finite number, got {dpi!r}")
    width = max(1, math.floor(doc.width_pt * value / 72.0 + 0.5))
    height = max(1, math.floor(doc.height_pt * value / 72.0 + 0.5))
    if (
        width > _MAX_DIMENSION_PX
        or height > _MAX_DIMENSION_PX
        or width * height > _MAX_PIXELS
    ):
        raise ValueError(
            f"PNG output would be {width}x{height} pixels at {value:g} dpi; "
            f"limit is {_MAX_DIMENSION_PX}px per side and {_MAX_PIXELS:,} total "
            "pixels; lower dpi"
        )
    return width, height


def _with_resolution(png: bytes, dpi: float) -> bytes:
    """Record the printed size, which PNG stores in whole pixels per meter."""
    per_meter = max(1, round(dpi / 0.0254))
    body = b"pHYs" + struct.pack(">IIB", per_meter, per_meter, 1)
    # The signature is 8 bytes and the header chunk that must come first is 25.
    return png[:33] + struct.pack(">I", 9) + body + struct.pack(">I", zlib.crc32(body)) + png[33:]


def render_png(
    doc: Document,
    fonts: Fonts,
    *,
    dpi: float = _DEFAULT_DPI,
) -> bytes:
    """Replay a resolved document to transparent PNG bytes at ``dpi``."""
    width, height = _pixel_dimensions(doc, dpi)
    svg = render_svg(doc, fonts, pixels=(width, height))
    rasterizer = _load_resvg()
    png = rasterizer.svg_to_bytes(
        svg_string=svg,
        width=width,
        height=height,
        skip_system_fonts=True,
        shape_rendering="geometric_precision",
        text_rendering="geometric_precision",
        image_rendering="optimize_quality",
    )
    if not isinstance(png, bytes) or not png.startswith(_PNG_SIGNATURE):
        raise RuntimeError("PNG rasterizer returned an invalid PNG payload")
    return _with_resolution(png, dpi)
