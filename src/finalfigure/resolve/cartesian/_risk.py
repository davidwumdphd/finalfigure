"""The table of patients still at risk, in rows under the x axis of a survival plot."""

from collections.abc import Callable

from finalfigure import guides
from finalfigure.geom import Group, Rect
from finalfigure.layout import bottom_band
from finalfigure.resolve.pipeline import ResolvedFigure
from finalfigure.spec.data import Table
from finalfigure.spec.nodes import Figure, LinearScale, RiskTable
from finalfigure.stats import duration
from finalfigure.text import line_height, measure_pt

from ._chrome import _tick_theme

_NAME_GAP_PT = 8.0


def _note(fig: Figure) -> RiskTable | None:
    return next((note for note in fig.annotations if isinstance(note, RiskTable)), None)


def _rows(note: RiskTable, ir1: ResolvedFigure, table: Table) -> dict[str, list[float]]:
    """Each group's follow-up times, in the order of the legend."""
    times = table.durations(note.time, "at-risk table")
    if note.by is None:
        return {"": times}
    column = table.column(note.by)
    names = list(map(str, column.values))
    # The same groups as the curves: none that is blank or left out of the color scale.
    order = ir1.sorted_orgs if set(names) & set(ir1.sorted_orgs) else column.in_order(set(names) - {""})
    return {name: [t for t, own in zip(times, names) if own == name] for name in order if name in names}


def risk_room(fig: Figure, ir1: ResolvedFigure, table: Table, inter: bytes) -> tuple[float, float]:
    """The space the table needs at the left of the plot and below its x axis."""
    note = _note(fig)
    if note is None:
        return 0.0, 0.0
    if not isinstance(fig.scales["x"], LinearScale):
        raise ValueError("an at-risk table needs a linear x axis of times")
    rows, size = _rows(note, ir1, table), ir1.theme.label_size_pt
    left = max(measure_pt(inter, name, size) + _NAME_GAP_PT + measure_pt(inter, str(len(times)), size) / 2.0
               for name, times in rows.items())
    return left, (len(rows) + 1.5) * line_height(inter, size)


def risk_table(
    fig: Figure, ir1: ResolvedFigure, table: Table, panel: Rect, x: Callable[[object], float], inter: bytes,
) -> tuple[Group, ...]:
    note = _note(fig)
    if note is None:
        return ()
    left, _ = risk_room(fig, ir1, table, inter)
    theme, size = ir1.theme, ir1.theme.label_size_pt
    row = line_height(inter, size)
    y = panel.y + panel.h + bottom_band(inter, (), _tick_theme(fig, theme, "x")) + 1.5 * row
    items = [guides.place_text(inter, note.title, size, theme.ink, x=panel.x - left, y=y, align="left")]
    ticks = [tick for tick in fig.scales["x"].ticks if tick >= 0]
    for name, times in _rows(note, ir1, table).items():
        y += row
        if name:
            items.append(guides.place_text(inter, name, size, theme.ink, x=panel.x - left, y=y, align="left"))
        items += [
            guides.place_text(inter, str(sum(time >= duration(tick) for time in times)), size, theme.ink, x=x(tick), y=y, align="center")
            for tick in ticks
        ]
    return (Group(role="axis", id="at-risk", items=tuple(items)),)
