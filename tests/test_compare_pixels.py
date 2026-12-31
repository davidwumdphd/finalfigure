"""Which pixel differences the comparison page treats as a tiny shift."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "src/finalfigure/assets/pages/compare.js"
WHITE, BLACK, RED, GREEN = [255] * 3, [0] * 3, [255, 0, 0], [0, 255, 0]
WIDTH, HEIGHT = 12, 3


def _row(**pixels: list[int]) -> list[list[int]]:
    row = [WHITE] * WIDTH * HEIGHT
    for name, color in pixels.items():
        row[WIDTH + int(name[1:])] = color
    return row


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
@pytest.mark.parametrize(
    ("before", "after", "at", "moved"),
    [
        (_row(x5=BLACK), _row(x6=BLACK), 5, False),
        (_row(x5=BLACK), _row(x9=BLACK), 5, True),
        (_row(x5=[128] * 3), _row(x5=BLACK), 5, False),
        # Yellow is within the range of red and green in every channel, but is a mix of neither.
        (_row(x5=[255, 255, 0]), _row(x4=RED, x6=GREEN), 5, True),
        # The last pixel of one row is not next to the first pixel of the following row.
        (_row(x11=BLACK), [WHITE] * WIDTH * 2 + [BLACK] + [WHITE] * (WIDTH - 1), 11, True),
    ],
)
def test_tiny_shift_needs_a_real_neighboring_color(
    before: list[list[int]], after: list[list[int]], at: int, moved: bool,
) -> None:
    functions = SCRIPT.read_text().split("// The page.")[0]
    images = json.dumps([[value for pixel in image for value in (*pixel, 255)] for image in (before, after)])
    call = f"const [a, b] = {images}; console.log(moved(a, b, {4 * (WIDTH + at)}, {WIDTH}));"
    result = subprocess.run(["node", "-e", functions + call], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == str(moved).lower()
