"""SVG coordinates carry the IR3 document's full 0.001pt precision.

``_num`` formatted with ``:g``, which is six significant digits. A three-decimal
value at or above 1000pt needs seven, so SVG and IR3 disagreed on exactly the
canvas sizes the publication-page work introduced.
"""

from __future__ import annotations

import pytest

from finalfigure.export.svg import _num


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1234.5678, "1234.568"),
        (-1234.568, "-1234.568"),
        (1e7 + 0.5, "10000000.5"),
        (-0.0, "0"),
        (-3.0, "-3"),
    ],
)
def test_num_keeps_three_decimals_at_every_magnitude(
    value: float, expected: str
) -> None:
    assert _num(value) == expected
