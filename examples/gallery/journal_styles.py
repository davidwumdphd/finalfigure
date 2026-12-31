"""One simulated trial in finalfigure's own look and in the styles of journals."""

from __future__ import annotations

import math
from random import Random

import finalfigure as ff

ARMS = ("Drug", "Placebo")


def patients() -> list[dict[str, object]]:
    """When each patient relapsed, died or left the trial."""
    rng = Random(11)
    rows: list[dict[str, object]] = []
    for arm, rate in zip(ARMS, (50, 27), strict=True):
        for _ in range(240):
            event, leaves = rng.expovariate(1 / rate), min(36.0, rng.uniform(18, 60))
            rows.append({"arm": arm, "months": min(event, leaves), "event": int(event <= leaves)})
    return rows


def hazard_ratio(rows: list[dict[str, object]]) -> tuple[float, float, float]:
    """The hazard ratio, drug to placebo, and its 95% interval, from a log-rank test."""
    seen, expected = dict.fromkeys(ARMS, 0), dict.fromkeys(ARMS, 0.0)
    for event in (row for row in rows if row["event"]):
        at_risk = {arm: sum(r["arm"] == arm and r["months"] >= event["months"] for r in rows) for arm in ARMS}
        seen[event["arm"]] += 1
        for arm in ARMS:
            expected[arm] += at_risk[arm] / sum(at_risk.values())
    drug, placebo = (seen[arm] / expected[arm] for arm in ARMS)
    error = 1.96 * math.sqrt(sum(1 / expected[arm] for arm in ARMS))
    ratio = drug / placebo
    return ratio, ratio * math.exp(-error), ratio * math.exp(error)


def survival() -> ff.FigureBuilder:
    rows = patients()
    ratio, low, high = hazard_ratio(rows)
    note = {"align": "right", "size": 6.5}
    return (
        ff.Figure({name: [row[name] for row in rows] for name in rows[0]}, id="survival")
        .survival("months", "event", "arm", censored=False, at_risk=True)
        .add(ff.text(content="Hazard ratio for relapse or death,", **note), x=ff.val(36), y=ff.val(94))
        .add(ff.text(content=f"{ratio:.2f} (95% CI, {low:.2f} to {high:.2f})", **note), x=ff.val(36), y=ff.val(86))
        .scale(x=ff.linear(domain=[0, 36], ticks=range(0, 37, 6)))
        .guide(axis="x", title="Months since Randomization")
        .guide(axis="y", title="Alive without Relapse (%)")
        .guide(grid="x")
    )


def symptoms() -> ff.FigureBuilder:
    rows = []
    for arm, drop, pace, shift in (("Drug", 17.5, 6.5, -0.35), ("Placebo", 6.0, 7.0, 0.35)):
        for week in range(0, 25, 4):
            mean = -drop * (1 - math.exp(-week / pace))
            half = 1.1 + 0.045 * week if week else 0.0
            rows.append({"arm": arm, "week": week + shift, "mean": mean, "low": mean - half, "high": mean + half})
    return (
        ff.Figure({name: [row[name] for row in rows] for name in rows[0]}, id="symptoms")
        .add(ff.segment(width=0.75, cap=4), x="week", y="low", y2="high", color="arm")
        .add(ff.line(width=1.25), x="week", y="mean", color="arm")
        .add(ff.point(r=2.4), x="week", y="mean", color="arm")
        .scale(x=ff.linear(domain=[-1, 25], ticks=range(0, 25, 4)), y=ff.linear(domain=[-22, 2], ticks=range(-20, 1, 5)))
        .guide(axis="x", title="Weeks since Randomization")
        .guide(axis="y", title="Change in Symptom Score")
        .guide(grid="x")
    )


def response() -> ff.FigureBuilder:
    rng = Random(8)
    changes = sorted(
        ((max(-100.0, rng.gauss(middle, spread)), arm)
         for arm, middle, spread in (("Drug", -38, 34), ("Placebo", 8, 30)) for _ in range(30)),
        reverse=True,
    )
    rows = [{"patient": i, "change": change, "arm": arm} for i, (change, arm) in enumerate(changes)]
    return (
        ff.Figure({name: [row[name] for row in rows] for name in rows[0]}, id="response")
        .add(ff.bar(size=5.2, corner_radius=1.2), x="patient", y="change", color="arm")
        .add(ff.rule(width=0.75), y=ff.val(0))
        .add(ff.rule(width=0.6, dash=(3, 2)), y=ff.val(-30))
        .add(ff.text(content="30% smaller", align="left", size=6.5, dy=7), x=ff.val(0), y=ff.val(-30))
        .scale(x=ff.linear(domain=[-1, len(rows)], ticks=[]), y=ff.linear(domain=[-105, 80], ticks=[-100, -50, 0, 50]))
        .guide(axis="x", title="")
        .guide(axis="y", title="Change in Tumor Size (%)")
        .guide(grid="x")
        .guide(legend="color", orient="top")
        .frame(40, 4, 22, 6)
    )


def draw(style: str = "house") -> ff.PageBuilder:
    """The trial in one style. Only the last line differs between them."""
    page = (
        ff.page(id="trial", size=(468, 370), margins=6, row_gap=12, unit="pt", labels="a", label_size=8.5)
        .row([survival(), symptoms()], widths=[258, 186], height=192, gap=12, unit="pt",
             titles=["Relapse-free Survival", "Symptom Score"])
        .row([response()], widths=[456], height=118, unit="pt", titles=["Tumor Response"])
    )
    return page if style == "house" else page.theme(style)
