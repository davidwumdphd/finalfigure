"""Read PNG and JPEG files well enough to place them in a figure.

The picture's own compressed pixels are kept, never sampled again. Everything else in the
file is left out, because cameras and scanners store places, dates and names there.
"""

import re
import struct
import zlib
from collections.abc import Iterator
from itertools import accumulate, batched
from typing import NamedTuple

from finalfigure.geom import Image

_PNG = b"\x89PNG\r\n\x1a\n"
_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}  # samples per pixel for each PNG color type
_KEPT_CHUNKS = (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND")
_JPEG_FRAMES = {*range(0xC0, 0xD0)} - {0xC4, 0xC8, 0xCC}
_JPEG_SCAN, _JPEG_END = 0xDA, 0xD9
# In a scan, FF is data before 00 and a restart mark before D0 to D7.
_AFTER_SCAN = re.compile(rb"\xff[^\x00\xff\xd0-\xd7]")
# Everything a program can add, but for 0xEE, which says how the colors are stored.
_JFIF = 0xE0
_JPEG_NOTES = {*range(0xE1, 0xF0), 0xFE} - {0xEE}


_ON_ITS_SIDE = ("the picture is stored on its side, and some programs would show it that way; "
                "open it, turn it upright and save it again")


def read_image(data: bytes) -> Image:
    """The picture in a PNG or JPEG file, one point per pixel."""
    try:
        if data.startswith(_PNG):
            return _read_png(data)
        if data.startswith(b"\xff\xd8"):
            return _read_jpeg(data)
    except (struct.error, IndexError):
        raise ValueError("the file is damaged or cut short") from None
    kind = "a TIFF" if data[:4] in (b"II*\0", b"MM\0*") else "not a PNG or JPEG"
    raise ValueError(f"the file is {kind}; save it as a PNG")


def _png_chunks(data: bytes) -> list[tuple[bytes, bytes]]:
    at, chunks = len(_PNG), []
    while not chunks or chunks[-1][0] != b"IEND":
        size, name = struct.unpack_from(">I4s", data, at)
        body = data[at + 8:at + 8 + size]
        if data[at + 8 + size:at + 12 + size] != struct.pack(">I", zlib.crc32(name + body)):
            raise ValueError("the file is damaged or cut short")
        chunks.append((name, body))
        at += size + 12
    return chunks


def _read_png(data: bytes) -> Image:
    chunks = _png_chunks(data)
    width, height, depth, color, _, _, interlaced = struct.unpack(">IIBBBBB", chunks[0][1])
    if any(name == b"eXIf" and _turned(body) for name, body in chunks):
        raise ValueError(_ON_ITS_SIDE)
    if interlaced:
        raise ValueError("the PNG is interlaced; save it again without interlacing")
    if color == 3 and depth < 8 and any(name == b"tRNS" for name, _ in chunks):
        raise ValueError(f"the PNG has transparency in {2 ** depth} colors; save it as an RGB PNG")
    kept = b"".join(
        struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))
        for name, body in chunks if name in _KEPT_CHUNKS
    )
    return Image(_PNG + kept, "png", width, height, width, height)


def _jpeg_segments(data: bytes) -> Iterator[tuple[int, bytes]]:
    """Each segment and its marker. Phones add a second picture or notes after the last."""
    at = 2
    while True:
        while data[at + 1] == 0xFF:
            at += 1
        marker = data[at + 1]
        if marker == _JPEG_END:
            yield marker, data[at:at + 2]
            return
        end = at + 2 + struct.unpack_from(">H", data, at + 2)[0]
        if marker == _JPEG_SCAN:
            if (after := _AFTER_SCAN.search(data, end)) is None:
                raise ValueError("the file is damaged or cut short")
            end = after.start()
        yield marker, data[at:end]
        at = end


def _jpeg_frame(data: bytes) -> tuple[int, int, int]:
    """Height, width and colors per pixel."""
    for marker, segment in _jpeg_segments(data):
        if marker in _JPEG_FRAMES:
            return struct.unpack_from(">HHB", segment, 5)
    raise ValueError("the file is damaged or cut short")


def jpeg_is_gray(image: Image) -> bool:
    return _jpeg_frame(image.data)[2] == 1


def _read_jpeg(data: bytes) -> Image:
    kept = [data[:2]]
    for marker, segment in _jpeg_segments(data):
        if marker == 0xE1 and segment[4:10] == b"Exif\0\0" and _turned(segment[10:]):
            raise ValueError(_ON_ITS_SIDE)
        if marker == _JFIF:
            if segment[4:9] == b"JFIF\0":  # without the small copy of the picture it can hold
                kept.append(b"\xff\xe0\0\x10" + segment[4:16] + b"\0\0")
        elif marker not in _JPEG_NOTES:
            kept.append(segment)
    height, width, channels = _jpeg_frame(data)
    if channels not in (1, 3):
        raise ValueError("the JPEG has CMYK colors; save it as RGB")
    return Image(b"".join(kept), "jpeg", width, height, width, height)


def _turned(exif: bytes) -> bool:
    order = "<" if exif[:2] == b"II" else ">"
    try:
        start, = struct.unpack_from(order + "I", exif, 4)
        count, = struct.unpack_from(order + "H", exif, start)
        for i in range(count):
            tag, _, _, value = struct.unpack_from(order + "HHIH", exif, start + 2 + 12 * i)
            if tag == 0x0112:
                return value > 1
    except struct.error:  # notes no program can read turn nothing
        pass
    return False


class Pixels(NamedTuple):
    """A PNG's pixels the way a PDF stores them. ``packed`` is still in the PNG's own
    compression, and ``alpha`` is the opacity of each pixel."""

    data: bytes
    packed: bool
    channels: int
    depth: int
    palette: bytes = b""
    alpha: bytes = b""
    clear: tuple[int, ...] = ()  # the one color that is transparent


def png_pixels(image: Image) -> Pixels:
    parts: dict[bytes, bytes] = {}
    for name, body in _png_chunks(image.data):
        parts[name] = parts.get(name, b"") + body
    depth, color = parts[b"IHDR"][8:10]
    channels, palette, clear = _CHANNELS[color], parts.get(b"PLTE", b""), parts.get(b"tRNS", b"")
    packed = parts[b"IDAT"]
    if color in (0, 2):
        return Pixels(packed, True, channels, depth, clear=struct.unpack(f">{len(clear) // 2}H", clear))
    if color == 3:
        opacity = clear.ljust(256, b"\xff")
        alpha = b"".join(_rows(packed, image.cols, 1)).translate(opacity) if clear else b""
        return Pixels(packed, True, 1, depth, palette, alpha)
    # PDF keeps opacity apart from color.
    sample = depth // 8
    pixel, solid = channels * sample, (channels - 1) * sample
    pixels = b"".join(_rows(packed, image.cols * pixel, pixel))
    colors, alpha = bytearray(len(pixels) // pixel * solid), bytearray(len(pixels) // pixel * sample)
    for i in range(solid):
        colors[i::solid] = pixels[i::pixel]
    for i in range(sample):
        alpha[i::sample] = pixels[solid + i::pixel]
    opaque = alpha.count(0xFF) == len(alpha)
    return Pixels(bytes(colors), False, channels - 1, depth, alpha=b"" if opaque else bytes(alpha))


def _rows(packed: bytes, width: int, pixel: int) -> list[bytes]:
    """Undo the PNG filters. Each row says how it was written: as the difference from the
    pixel to its left, the one above, their mean, or the nearest of three neighbors."""
    rows, above = [], bytes(width)
    for kind, *line in batched(zlib.decompress(packed), width + 1):
        if kind == 1:
            for c in range(pixel):
                line[c::pixel] = [v & 255 for v in accumulate(line[c::pixel])]
        elif kind == 2:
            line = [(v + b) & 255 for v, b in zip(line, above)]
        elif kind == 3:
            for i, b in enumerate(above):
                line[i] = (line[i] + ((line[i - pixel] if i >= pixel else 0) + b) // 2) & 255
        elif kind == 4:
            for i, b in enumerate(above):
                a, c = (line[i - pixel], above[i - pixel]) if i >= pixel else (0, 0)
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        above = bytes(line)
        rows.append(above)
    return rows
