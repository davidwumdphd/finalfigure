"""Pictures in figures: the pixels must arrive unchanged, and nothing private with them."""

import io
import itertools
import zlib
from pathlib import Path

import pytest
from PIL import Image, PngImagePlugin
from pypdf import PdfReader

import finalfigure as ff
from finalfigure.geom import Path as Shape
from finalfigure.images import png_pixels, read_image
from finalfigure.resolve.pipeline import ResolveError

SIZE = 24, 16


def _picture(mode: str) -> Image.Image:
    # Smooth across, stepped down and noisy in one channel, so that a PNG uses every filter.
    picture = Image.new("RGBA", SIZE)
    picture.putdata([
        ((x * 9) % 256, (y * 13 + x) % 256, (x * x * 7 + y * 31) % 256, 255 - (x * y) % 200)
        for y in range(SIZE[1]) for x in range(SIZE[0])
    ])
    return picture if mode == "RGBA" else picture.convert(mode)


def _save(path: Path, mode: str, **options: object) -> Path:
    _picture(mode).save(path, **options)
    return path


@pytest.mark.parametrize("mode", ["RGB", "RGBA", "L", "LA", "P", "1"])
def test_pdf_holds_the_pixels_of_a_png(mode: str, tmp_path: Path) -> None:
    path = _save(tmp_path / "in.png", mode)
    pdf = ff.to_pdf(ff.image(path.name, root=tmp_path), root=tmp_path)
    kept = PdfReader(io.BytesIO(pdf)).pages[0].images[0].image
    assert kept is not None and kept.size == SIZE
    if mode != "1":  # pypdf reads these the other way round
        assert kept.convert("RGBA").tobytes() == Image.open(path).convert("RGBA").tobytes()


@pytest.mark.parametrize("kind", range(5))
def test_png_filters_are_undone(kind: int) -> None:
    width = 4 * SIZE[0]
    packed, above = b"", bytes(width)
    for row in itertools.batched(_picture("RGBA").tobytes(), width):
        line = bytearray()
        for i, value in enumerate(row):
            a, c = (row[i - 4], above[i - 4]) if i >= 4 else (0, 0)
            b = above[i]
            nearest = min((a, b, c), key=lambda v: abs(a + b - c - v))
            line.append((value - (0, a, b, (a + b) // 2, nearest)[kind]) & 255)
        packed += bytes([kind]) + line
        above = row
    image = read_image(_png(zlib.compress(packed)))
    pixels = png_pixels(image)
    assert pixels.data == _picture("RGBA").convert("RGB").tobytes()
    assert pixels.alpha == _picture("RGBA").getchannel("A").tobytes()


def _png(packed: bytes) -> bytes:
    chunk = PngImagePlugin.putchunk
    out = io.BytesIO(b"\x89PNG\r\n\x1a\n")
    out.seek(0, 2)
    chunk(out, b"IHDR", b"".join(n.to_bytes(4, "big") for n in SIZE) + bytes([8, 6, 0, 0, 0]))
    chunk(out, b"IDAT", packed)
    chunk(out, b"IEND", b"")
    return out.getvalue()


def test_notes_stored_in_a_picture_are_left_out(tmp_path: Path) -> None:
    exif = Image.Exif()
    exif[0x010E] = "Jane Example 1960"
    jpeg = _save(tmp_path / "in.jpg", "RGB", exif=exif, comment=b"Jane Example")
    notes = PngImagePlugin.PngInfo()
    notes.add_text("Patient", "Jane Example")
    png = _save(tmp_path / "in.png", "RGB", pnginfo=notes)
    for path in (jpeg, png):
        assert b"Jane Example" in path.read_bytes()
        kept = read_image(path.read_bytes()).data
        assert b"Jane" not in kept
        assert Image.open(io.BytesIO(kept)).tobytes() == Image.open(path).tobytes()


@pytest.mark.parametrize("progressive", [False, True])
def test_a_second_picture_after_a_jpeg_is_left_out(progressive: bool, tmp_path: Path) -> None:
    exif = Image.Exif()
    exif[0x010E] = "Jane Example"
    second = _save(tmp_path / "second.jpg", "RGB", exif=exif).read_bytes()
    whole = _save(tmp_path / "in.jpg", "RGB", progressive=progressive).read_bytes()
    small_copy = b"\xff\xe0" + (16 + 12).to_bytes(2, "big") + whole[6:18] + b"\2\2" + b"Jane Example"
    kept = read_image(whole[:2] + small_copy + whole[20:] + second).data
    assert kept == read_image(whole).data == whole
    with pytest.raises(ValueError, match="cut short"):
        read_image(whole[:-40])


def test_a_damaged_png_is_refused(tmp_path: Path) -> None:
    data = bytearray(_save(tmp_path / "in.png", "RGB").read_bytes())
    data[data.index(b"IDAT") + 7] ^= 64
    with pytest.raises(ValueError, match="damaged"):
        read_image(bytes(data))


def test_pictures_that_programs_would_show_differently_are_refused(tmp_path: Path) -> None:
    exif = Image.Exif()
    exif[0x0112] = 6
    turned = _save(tmp_path / "turned.jpg", "RGB", exif=exif)
    cmyk = _save(tmp_path / "cmyk.jpg", "CMYK")
    tiff = _save(tmp_path / "scan.tif", "RGB")
    cut = tmp_path / "cut.png"
    cut.write_bytes(_save(tmp_path / "whole.png", "RGB").read_bytes()[:60])
    for path, problem in ((turned, "on its side"), (cmyk, "CMYK"), (tiff, "TIFF"), (cut, "cut short")):
        with pytest.raises(ValueError, match=problem):
            ff.image(path.name, root=tmp_path)


def test_a_changed_picture_stops_the_figure(tmp_path: Path) -> None:
    path = _save(tmp_path / "in.png", "RGB")
    figure = ff.image(path.name, root=tmp_path)
    _save(path, "L")
    with pytest.raises(ResolveError, match="has changed since"):
        figure.resolve(root=tmp_path)


def test_scale_bar_and_marks_follow_the_pixels(tmp_path: Path) -> None:
    _save(tmp_path / "in.png", "RGB")
    # 24 pixels across 240 points, after 20 points of margin: 10 points a pixel.
    figure = ff.image("in.png", {"px": [12.0], "py": [4.0]}, root=tmp_path, width=260, unit="pt",
                      margins=(20, 0, 30, 0), pixel_size=0.5, scale_bar=4)
    drawn = dict((group.id, group) for _, group in figure.add(ff.point(), x="px", y="py").resolve(root=tmp_path).root.items)
    (at, picture), = drawn["image"].items
    assert (at.x, at.y, picture.w, picture.h) == pytest.approx((20, 30, 240, 160))
    bar = next(item for _, item in drawn["image-writing"].items if isinstance(item, Shape))
    assert max(bar.points[::2]) == pytest.approx(80)
    (_, series), = drawn["series"].items
    assert series.items[0][1].positions[0] == pytest.approx((140, 70))


def test_a_picture_survives_saving_and_reading_back(tmp_path: Path) -> None:
    _save(tmp_path / "in.png", "RGBA")
    page = ff.page(size=(3, 3), labels="A").row([ff.image("in.png", root=tmp_path, label="GFP")], widths=[2], height=1.5)
    svg = ff.to_svg(page, root=tmp_path)
    saved = ff.PageBuilder.load(page.save_spec(tmp_path))
    assert ff.to_svg(saved, root=tmp_path) == svg
    (tmp_path / "page.svg").write_text(svg, encoding="utf-8")
    assert ff.to_svg(ff.read_svg(tmp_path / "page.svg")) == svg


def test_coarse_pictures_are_reported(tmp_path: Path) -> None:
    _save(tmp_path / "in.png", "RGB")
    figure = ff.image("in.png", root=tmp_path, width=0.1).checks(image_dpi=300)
    with pytest.raises(ResolveError, match="240 pixels per inch, fewer than 300; print it at most 0.08 in"):
        figure.resolve(root=tmp_path)
    fits = figure.size(0.08, 0.06)
    with pytest.raises(ValueError, match="checks its image resolution"):
        ff.to_svg(fits, root=tmp_path, width_pt=20)
    assert ff.to_svg(fits, root=tmp_path, width_pt=5)
