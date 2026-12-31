"""Draw every example: uv run python examples/gallery/draw.py

The ten figures go to ``figures`` as SVG, PDF and PNG, and the single plots to ``plots`` as PNG.
"""

from __future__ import annotations

import os
import runpy
import sys
import tempfile
from pathlib import Path

from PIL import Image

import finalfigure as ff

import atlas
import chaos
import combinations
import distributions
import expression
import flow
import journal_styles
import landscape
import rhythms
import trial
import waves

HERE = Path(__file__).resolve().parent
FIGURES = [rhythms, trial, atlas, expression, landscape, flow, combinations, distributions, waves, chaos]


def save_png(plot: ff.FigureBuilder | ff.PageBuilder, path: Path) -> None:
    """A PNG on white, so that it can be read on GitHub's dark theme."""
    ff.savefig(plot, path, dpi=200)
    with Image.open(path) as image:
        page = Image.new("RGBA", image.size, "white")
        page.alpha_composite(image.convert("RGBA"))
        page.convert("RGB").save(path, dpi=(200, 200), optimize=True)


def main() -> None:
    out = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else HERE
    for folder in ("figures", "plots"):
        (out / folder).mkdir(parents=True, exist_ok=True)
    for number, module in enumerate(FIGURES, 1):
        figure = module.draw()
        for kind in ("svg", "pdf"):
            ff.savefig(figure, out / f"figures/figure-{number}.{kind}")
        save_png(figure, out / f"figures/figure-{number}.png")
        print(f"Figure {number}: {module.__name__}", file=sys.stderr)
    for path in sorted((HERE / "single").glob("*.py")):
        save_png(runpy.run_path(str(path))["draw"](), out / f"plots/{path.stem}.png")
        print(path.stem, file=sys.stderr)
    for style in ("house", "nejm"):
        save_png(journal_styles.draw(style), out / f"plots/trial-{style}.png")
        print(f"trial-{style}", file=sys.stderr)
    with tempfile.TemporaryDirectory() as scratch:
        os.chdir(scratch)  # Each everyday script saves its own SVG where it runs.
        for path in sorted((HERE / "everyday").glob("*.py")):
            save_png(runpy.run_path(str(path))["plot"].size(4.4, 3.4), out / f"plots/{path.stem}.png")
            print(path.stem, file=sys.stderr)
        os.chdir(HERE)


if __name__ == "__main__":
    main()
