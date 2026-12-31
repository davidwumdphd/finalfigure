"""A page asks a plot for an exact panel; text past the panel limits what it can give."""

from pathlib import Path

import pytest

import finalfigure as ff
from _marks_cases import _panel
from finalfigure.geom import Document
from finalfigure.layout import PanelRequest, PanelTarget
from finalfigure.resolve import resolve


def _labeled(across: bool = False, **text: float) -> ff.FigureBuilder:
    data = {"at": [0.0, 1.0, 0.0, 1.0], "y": [0.0, 1.0, 1.5, 2.0], "arm": ["A", "A", "B", "B"]}
    plot = ff.Figure(data).size(320, 220, unit="pt")
    ends = [(1.0, 1.0), (1.0, 2.0)]
    if across:
        plot = ff.Figure({"event": ["Fatigue", "Rash"], "share": [41.5, 28.0]}).size(300, 160, unit="pt").add(
            ff.bar(size=14), x="share", y="event")
        ends = [(54.0, "Fatigue"), (54.0, "Rash")]
    else:
        plot = plot.add(ff.line(), x="at", y="y", color="arm").guide(legend="none")
    for x, y in ends:
        plot = plot.add(ff.text(content="41.5%", **text), x=ff.val(x), y=ff.val(y))
    end = 50 if across else 1
    return plot.scale(x=ff.linear(domain=[0, end], ticks=[0, end], tick_labels=["0", "all"]))


def _ask(plot: ff.FigureBuilder, **target: tuple[float, float]) -> tuple[Document, PanelRequest]:
    request = PanelRequest(target=PanelTarget(**target))
    return resolve(plot.spec(), root=Path("."), panel=request), request


@pytest.mark.parametrize("plot", [
    _labeled(dy=-12), _labeled(dx=10, align="left"), _labeled(across=True, align="left"),
], ids=["above", "beside", "past the axis"])
def test_asking_for_the_natural_panel_changes_nothing(plot: ff.FigureBuilder) -> None:
    natural = plot.resolve()
    panel = _panel(natural)
    x, y = (panel.x, panel.w), (panel.y, panel.h)
    for target in ({"x": x}, {"y": y}, {"x": x, "y": y}):
        drawing, request = _ask(plot, **target)
        assert request.report.honored
        assert drawing.to_json() == natural.to_json()


def test_a_panel_too_wide_for_its_labels_is_refused() -> None:
    plot = _labeled(dx=10, align="left")
    natural = plot.resolve()
    panel = _panel(natural)
    drawing, request = _ask(plot, x=(panel.x, natural.width_pt - 12 - panel.x))
    report = request.report
    assert not report.honored
    assert drawing.to_json() == natural.to_json()
    assert report.usable.x + report.usable.w - report.required.right == panel.x + panel.w
