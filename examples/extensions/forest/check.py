"""Check the installed recipe and a collaborator's copy at two print widths."""

import argparse
import re
from functools import partial
from importlib.util import find_spec
from pathlib import Path
from xml.etree import ElementTree as ET

import finalfigure as ff

FORMATS = ("svg", "pdf", "png", "html")


def author(out: Path) -> None:
    from finalfigure_forest import forest

    data = {"row": ["A", "B"], "mid": [-2, 3], "lo": [-3, 0], "hi": [0, 5]}

    draw = partial(
        forest, category="row", estimate="mid", low="lo", high="hi", order=["B", "A"]
    )

    def frame(plot: ff.FigureBuilder) -> ff.FigureBuilder:
        return (
            plot.scale(x=ff.linear(domain=[-4, 6], ticks=[-4, 1, 6]))
            .frame(48, 12, 20, 36)
            .size(260, 144, unit="pt")
        )

    base = ff.Figure(data, id="effects")
    check_positions(frame(draw(base)), 260, reference=0)
    assert 'data-id="rule"' not in frame(draw(base, reference=None)).to_svg()
    plot = frame(draw(base, reference=1))
    plot.save(out)
    for ext in FORMATS:
        plot.savefig(out / f"author.{ext}")
    reversed_rows = {name: values[::-1] for name, values in data.items()}
    reordered = frame(draw(ff.Figure(reversed_rows, id="effects"), reference=1))
    assert reordered.to_svg() == plot.to_svg(), "row order changed the drawing"


def check_positions(plot: ff.FigureBuilder, width: int, reference: int) -> None:
    ff.check(plot.resolve(), overlaps=True, trimmed=True)
    svg = ET.fromstring(plot.to_svg())
    assert svg.attrib["width"] == f"{width}pt"

    def line(key: str) -> list[float]:
        paths = svg.findall(f".//*[@data-id='{key}']/{{*}}path")
        assert len(paths) == 1, f"expected one {key} at width {width}, got {len(paths)}"
        return [float(n) for n in re.findall(r"-?[\d.]+", paths[0].attrib["d"])[:4]]

    # Fixed margins leave 200 or 400 pt for ten units and 88 pt for two rows.
    def x(value: int) -> float:
        return 48 + (value + 4) * (width - 60) / 10

    assert line("rule") == [x(reference), 20, x(reference), 108]
    for key, y, lo, mid, hi in (("B", 42, 0, 3, 5), ("A", 86, -3, -2, 0)):
        (point,) = svg.findall(f".//{{*}}use[@data-key='{key}']")
        assert (float(point.attrib["x"]), float(point.attrib["y"])) == (x(mid), y), key
        assert line(f"segment/{key}") == [x(lo), y, x(hi), y], key


def reader(out: Path) -> None:
    assert find_spec("finalfigure_forest") is None, "use the reader environment"
    plot = ff.Figure.load(out / "effects/spec.json")
    for ext in FORMATS:
        copy = plot.savefig(out / f"reader.{ext}")
        assert copy.read_bytes() == (out / f"author.{ext}").read_bytes(), ext
    check_positions(plot, 260, reference=1)
    check_positions(plot.size(460, 144, unit="pt"), 460, reference=1)
    print(
        "Forest exports match and the estimates, bounds and reference line survived resizing"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("author", "reader"))
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    (author if args.mode == "author" else reader)(args.out.resolve())
