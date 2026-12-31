"""Approved palette arrays and the public selection contract."""


import pytest

from finalfigure.palettes import palette


# Independent frozen values from the approved catalog and its cited sources.
_APPROVED = {
    "okabe_ito": (
        "#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000",
    ),
    "redblue": (
        "#67001F", "#B2182B", "#D6604D", "#F4A582", "#FDDBC7", "#F7F7F7",
        "#D1E5F0", "#92C5DE", "#4393C3", "#2166AC", "#053061",
    ),
    "redblue_soft": (
        "#B2182B", "#EF8A62", "#FDDBC7", "#F7F7F7", "#D1E5F0", "#67A9CF", "#2166AC",
    ),
}


def test_continuous_selection_samples_full_ramp_rather_than_truncating() -> None:
    assert palette("redblue_soft", 4) == ("#B2182B", "#FDDBC7", "#D1E5F0", "#2166AC")
    sampled = palette("redblue_soft", 13)
    assert sampled[::2] == _APPROVED["redblue_soft"]
    assert sampled[1] not in _APPROVED["redblue_soft"]


def test_color_count_limits() -> None:
    with pytest.raises(ValueError, match="n must be positive"):
        palette("okabe_ito", 0)
    with pytest.raises(ValueError, match="continuous palette n must be at least 2"):
        palette("redblue", 1)
