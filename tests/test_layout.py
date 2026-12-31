"""Where the plot goes on the page, on its own or at a place a page row asks for."""

import pytest

from finalfigure.fonts import inter_static
from finalfigure.geom import Rect
from finalfigure.layout import PanelRequest, PanelTarget, left_band, place_panel
from finalfigure.theme import resolve_theme


def _place(target: PanelTarget | None = None, legend_h: float = 0.0) -> tuple[Rect, PanelRequest | None]:
    request = None if target is None else PanelRequest(target)
    # A plot 150pt high or more has wider labels.
    panel = place_panel(360.0, 240.0, 6.0, lambda height: 30.0 if height >= 150.0 else 20.0,
                        right=58.0, top=16.0, bottom=28.0, legend_h=legend_h, request=request)
    return panel, request


NATURAL = Rect(36.0, 22.0, 260.0, 184.0)


@pytest.mark.parametrize(("target", "expected", "honored"), [
    (None, NATURAL, True),
    (PanelTarget(x=(50.0, 200.0), y=(40.0, 100.0)), Rect(50.0, 40.0, 200.0, 100.0), True),
    (PanelTarget(y=(40.0, 100.0)), Rect(26.0, 40.0, 270.0, 100.0), True),
    (PanelTarget(x=(30.0, 200.0)), NATURAL, False),
    (PanelTarget(y=(40.0, 180.0)), NATURAL, False),
], ids=["alone", "both", "narrower-labels", "no-room-left", "no-room-below"])
def test_a_plot_takes_the_place_asked_for_or_keeps_its_own(
    target: PanelTarget | None, expected: Rect, honored: bool,
) -> None:
    panel, request = _place(target)
    assert panel == expected
    assert request is None or (request.report.honored, request.report.panel) == (honored, expected)


def test_a_legend_must_fit_beside_the_plot() -> None:
    with pytest.raises(ValueError, match="legend height 190.000pt exceeds"):
        _place(legend_h=190.0)


def test_the_widest_line_of_a_label_sets_the_space_on_the_left() -> None:
    font, theme = inter_static(400), resolve_theme("default")
    assert left_band(font, ["wide label", "a"], theme) == left_band(font, ["a\nwide label"], theme)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"x": (float("nan"), 10.0)},
        {"x": (0.0, 0.0)},
        {"y": (0.0, float("inf"))},
        # Neither axis: honored vacuously by every resolver, so a Page would
        # claim an alignment it never made.
        {},
    ],
)
def test_an_unrepresentable_target_raises(kwargs: dict) -> None:
    with pytest.raises(ValueError, match="PanelTarget"):
        PanelTarget(**kwargs)
