"""Survival estimates and dose-response curves against values worked out elsewhere."""

import math

import pytest

import finalfigure as ff
from _marks_cases import _walk
from finalfigure.fits import fit_dose_response, kaplan_meier
from finalfigure.geom import Path
from finalfigure.resolve.pipeline import ResolveError

# Remission weeks from a published leukemia trial (Freireich 1963), in every survival textbook.
WEEKS = [6, 6, 6, 6, 7, 9, 10, 10, 11, 13, 16, 17, 19, 20, 22, 23, 25, 32, 32, 34, 35]
RELAPSED = [1, 1, 1, 0, 1, 0, 1, 0, 0, 1, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0]

DOSES = [0.01, 0.03, 0.1, 0.3, 1.0, 3.0, 10.0, 30.0]
VIABILITY = [98.0, 101.0, 92.0, 81.0, 55.0, 24.0, 9.0, 6.0]


def test_survival_matches_the_textbook_curve() -> None:
    steps = [step for step in kaplan_meier(WEEKS, RELAPSED, 0.95) if step.events]
    assert [step.time for step in steps] == [6, 7, 10, 13, 16, 22, 23]
    assert [round(step.survival, 3) for step in steps] == [0.857, 0.807, 0.753, 0.690, 0.627, 0.538, 0.448]
    assert [step.at_risk for step in steps] == [21, 17, 15, 12, 11, 7, 6]
    # The interval, from lifelines 0.30.
    assert (steps[-1].low, steps[-1].high) == pytest.approx((0.188052, 0.680143), abs=1e-6)


def test_survival_lists_who_left_without_an_event() -> None:
    left = ff.table({"t": [1, 2, 3, 3, 4, 5], "e": [1, 0, 0, 1, 1, 0]}, ff.survival("t", "e", output="censored"))
    assert (left["time"], left["at_risk"], left["events"]) == ([2, 3, 5], [5, 4, 1], [0, 1, 0])
    assert left["survival"] == pytest.approx([500 / 6, 62.5, 31.25])


def test_survival_holds_its_value_on_a_reversed_axis() -> None:
    data = {"t": [1, 2, 3, 4, 5], "e": [1, 0, 0, 1, 0]}
    corners = []
    for ends in ([0, 5], [5, 0]):
        figure = ff.Figure(data).survival("t", "e").scale(x=ff.linear(domain=ends, ticks=ends)).frame(50, 50, 20, 40)
        curve = next(item for group, item in _walk(figure.resolve().root) if group.id == "series" and isinstance(item, Path))
        middle = figure.spec().size.width_pt() / 2.0
        corners.append({(round(abs(x - middle), 6), (x < middle) == (ends[0] == 0), round(y, 6))
                        for x, y in zip(curve.points[::2], curve.points[1::2])})
    assert corners[0] == corners[1]


def test_survival_that_ends_at_zero_keeps_a_finite_band() -> None:
    last = kaplan_meier([1, 2, 3], [1, 1, 1], 0.95)[-1]
    assert (last.survival, last.low, last.high) == (0.0, 0.0, 0.0)


def test_dose_response_matches_scipy() -> None:
    fit = fit_dose_response(DOSES, VIABILITY)
    assert math.exp(fit.log_ec50) == pytest.approx(1.0713690, rel=1e-6)
    assert (fit.bottom, fit.top, fit.slope) == pytest.approx((3.2046573, 99.4123973, -1.1802552), rel=1e-6)
    assert fit.ec50_interval(0.95) == pytest.approx((0.8440651, 1.3598851), rel=1e-5)


def test_dose_response_finds_a_steep_curve_between_two_doses() -> None:
    doses = [0.01, 0.1, 1.0, 10.0, 100.0]
    fit = fit_dose_response(doses, [100.0 / (1.0 + (dose / 20.0) ** 5) for dose in doses])
    assert (math.exp(fit.log_ec50), fit.slope) == pytest.approx((20.0, -5.0), rel=1e-6)


def test_dose_response_refuses_to_swap_a_held_end() -> None:
    with pytest.raises(ValueError, match="hold top= instead"):
        fit_dose_response(DOSES, VIABILITY, bottom=100.0)


def test_dose_response_ignores_row_order_and_can_hold_an_end() -> None:
    assert fit_dose_response(DOSES[::-1], VIABILITY[::-1]) == fit_dose_response(DOSES, VIABILITY)
    held = fit_dose_response(DOSES, VIABILITY, bottom=0.0, top=100.0)
    assert (held.bottom, held.top) == pytest.approx((0.0, 100.0), abs=1e-9)


@pytest.mark.parametrize("change,problem", [
    ({"v": [100.0, 99.0, 98.0, 97.0, 95.0, 92.0, 88.0, 80.0]}, "outside the tested doses"),
    ({"v": [100.0, 100.0, 100.0, 100.0, 0.0, 0.0, 0.0, 0.0]}, "do not settle the halfway dose"),
    ({"v": [5.0] * 8}, "same at every dose"),
    ({"dose": [0.0, *DOSES[1:]]}, "doses above zero"),
])
def test_an_undefined_halfway_dose_is_refused(change: dict, problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        ff.table({"dose": DOSES, "v": VIABILITY} | change, ff.dose_response("dose", "v", output="ec50"))


def test_survival_refuses_unclear_event_codes() -> None:
    with pytest.raises(ResolveError, match="got '2'"):
        ff.Figure({"t": [1, 2, 3], "status": [1, 2, 1]}).survival("t", "status").resolve()


def test_at_risk_table_counts_everyone_still_followed() -> None:
    figure = ff.Figure({"weeks": WEEKS, "relapsed": RELAPSED}).survival("weeks", "relapsed", at_risk=True).scale(
        x=ff.linear(domain=[0, 40], ticks=[0, 10, 20, 30, 40]))
    table = next(group for _, group in figure.resolve().root.items if group.id == "at-risk")
    assert [run.text for _, run in table.items] == ["No. at risk", "21", "15", "8", "4", "0"]
