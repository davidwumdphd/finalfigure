"""A simulated trial: symptom scores, survival, tumor response and subgroups."""

from __future__ import annotations

import math
from random import Random

import finalfigure as ff

from sheet import BLUE, CRIMSON, INK, LINE, MUTED, ORANGE, PINK, PURPLE, SLATE, TEAL, Sheet, axis, mix

ARMS = {"Placebo": MUTED, "Low dose": ORANGE, "High dose": BLUE}
# Text needs a darker gray than lines do.
ARM_TEXT = {**ARMS, "Placebo": SLATE}


def scores() -> ff.FigureBuilder:
    weeks = [0, 2, 4, 8, 12, 16, 20, 24]
    drop = {"Placebo": (4.0, 6.0), "Low dose": (11.5, 7.0), "High dose": (19.0, 6.0)}
    sheet = Sheet(
        "scores", 236, 168, frame=(30, 52, 14, 28), grid="x",
        x=axis(-0.8, 24.8, [0, 4, 8, 12, 16, 20, 24]), y=axis(6, 42, [10, 20, 30, 40]),
        x_title="Weeks since first dose", y_title="Symptom score",
    )
    for i, (arm, color) in enumerate(ARMS.items()):
        size, pace = drop[arm]
        mean = [36 - size * (1 - math.exp(-w / pace)) + 0.35 * math.sin(w + i) for w in weeks]
        half = [0.9 + 0.055 * w for w in weeks]
        sheet.area(weeks, [m - h for m, h in zip(mean, half, strict=True)], [m + h for m, h in zip(mean, half, strict=True)], color, 0.18)
        sheet.line(weeks, mean, color, 1.5)
        sheet.points(weeks, mean, color, 2.3, stroke_color="#FFFFFF", stroke_width=0.75)
        sheet.text(arm, 24, mean[-1], ARM_TEXT[arm], weight=600, dx=6)
    return sheet.build()


def survival() -> ff.FigureBuilder:
    rng = Random(67)
    sheet = Sheet(
        "survival", 204, 168, frame=(42, 8, 14, 60), grid="x",
        x=axis(0, 36, [0, 6, 12, 18, 24, 30, 36]),
        y=axis(0, 100, {0: "0%", 25: "25%", 50: "50%", 75: "75%", 100: "100%"}),
        x_title="Months", y_title="Alive without relapse",
    )
    rate = {"Placebo": 26, "Low dose": 33, "High dose": 42}
    patients, checks = 210, (0, 12, 24, 36)
    for row, (arm, color) in enumerate(ARMS.items()):
        alive, now, xs, ys, lost = patients, 100.0, [0.0], [100.0], []
        events = sorted((rng.expovariate(1 / rate[arm]), rng.uniform(20, 60)) for _ in range(patients))
        times = sorted((min(event, leave), event <= leave) for event, leave in events)
        for time, event in times:
            if time > 36:
                break
            if event:
                xs += [time, time]
                ys += [now, now * (1 - 1 / alive)]
                now = ys[-1]
            else:
                lost.append((time, now))
            alive -= 1
        sheet.line([*xs, 36], [*ys, now], color, 1.5)
        sheet.up([t for t, _ in lost], [s - 2.2 for _, s in lost], [s + 2.2 for _, s in lost], color, 0.75)
        for month in checks:
            at_risk = sum(time >= month for time, _ in times)
            sheet.text(str(at_risk), month, 0, ARM_TEXT[arm], 6, "center", dy=38 + 8 * row)
        sheet.text(arm, 0, 0, ARM_TEXT[arm], 6, weight=600, dx=-41, dy=38 + 8 * row)
    sheet.text("At risk", 0, 0, SLATE, 6, dx=-41, dy=29)
    return sheet.build()


def waterfall() -> ff.FigureBuilder:
    rng = Random(5)
    n = 72
    change = sorted((max(-100.0, rng.gauss(-28, 38)) for _ in range(n)), reverse=True)
    kinds = {"Growth": CRIMSON, "Stable": MUTED, "Partial response": "#7FA3D1", "Complete response": BLUE}

    def kind(value: float) -> str:
        if value > 20:
            return "Growth"
        if value > -30:
            return "Stable"
        return "Partial response" if value > -99 else "Complete response"

    sheet = Sheet(
        "waterfall", 440, 128, frame=(44, 6, 8, 12),
        x=axis(-0.5, n, []), y=axis(-104, 76, {-100: "−100%", -50: "−50%", 0: "0%", 50: "50%"}),
        y_title="Change in tumor size", axes="y",
    )
    xs = range(n)
    sheet.across([-0.5, -0.5], [34, n], [20, -30], SLATE, 0.6, dash=(3.0, 2.0))
    sheet.rects([x + 0.11 for x in xs], [x + 0.89 for x in xs], [0.0] * n, change, [kinds[kind(v)] for v in change],
                corner_radius=1.2, round_end="y2")
    sheet.across([-0.5], [n], [0], INK, 0.75)
    for i, (name, color) in enumerate(kinds.items()):
        y = 68 - 16.5 * i
        sheet.points([39], [y], color, 3.0)
        sheet.text(name, 39, y, INK, dx=8)
        sheet.text(str(sum(kind(v) == name for v in change)), 55, y, INK, 7, "right", 600)
    sheet.text("patients", 55, 68, SLATE, 6, dx=4)
    return sheet.build()


def subgroups() -> ff.FigureBuilder:
    # Hazard ratio and number of patients.
    groups = {
        "Age": (TEAL, {"Under 50": (0.52, 148), "50 to 64": (0.61, 171), "65 and over": (0.74, 101)}),
        "Sex": (PURPLE, {"Female": (0.58, 226), "Male": (0.66, 194)}),
        "Stage": (PINK, {"II": (0.49, 133), "III": (0.63, 204), "IV": (0.86, 83)}),
        "All patients": (BLUE, {"": (0.62, 420)}),
    }
    bottom, top = -0.45, 10.75
    ticks = {0.25: "0.25", 0.5: "0.5", 1.0: "1", 2.0: "2"}
    sheet = Sheet(
        "subgroups", 440, 212, frame=(124, 104, 16, 28),
        x=ff.log(domain=[0.25, 2.0], ticks=list(ticks), tick_labels=list(ticks.values())), y=axis(bottom, top, []),
        x_title="Hazard ratio, high dose vs. placebo", axes="x",
    )
    sheet.rects([0.25], [1.0], [bottom], [top], "#F4F7FB")
    sheet.up([0.25, 0.5, 2.0], [bottom] * 3, [top] * 3, LINE, 0.5)
    y = top
    for group, (color, members) in groups.items():
        y -= 0.45
        sheet.text(group, 0.25, y - 0.65, mix((color, INK), 0.2), 7, dx=-122, weight=600)
        for name, (ratio, n) in members.items():
            y -= 1
            # The standard error when 61% of patients relapse or die, split between two equal arms.
            error = 2 / math.sqrt(0.61 * n)
            tall = 0.85 * math.sqrt(n / 226)
            left, right = max(0.25, ratio * math.exp(-2.8 * error)), ratio * math.exp(2.8 * error)
            for low, high, fill in ((left, min(right, 1.0), mix(("#FFFFFF", color), 0.72)), (1.0, min(right, 2.0), "#CBD5E1")):
                if low >= high:
                    continue
                xs = [low * (high / low) ** (i / 80) for i in range(81)]
                curve = [y + tall * math.exp(-0.5 * (math.log(x / ratio) / error) ** 2) for x in xs]
                sheet.area(xs, [y] * 81, curve, fill)
            low, high = ratio * math.exp(-1.96 * error), ratio * math.exp(1.96 * error)
            sheet.across([low], [high], [y], mix((color, INK), 0.35), 1.75)
            sheet.points([ratio], [y], "#FFFFFF", 2.6, stroke_color=mix((color, INK), 0.35), stroke_width=1.25)
            sheet.text(name, 0.25, y + 0.35, INK, 7, dx=-88)
            sheet.text(str(n), 0.25, y + 0.35, SLATE, 7, "right", dx=-10)
            sheet.text(f"{ratio:.2f}", 2.0, y + 0.35, INK, 7, "right", 600, dx=32)
            sheet.text(f"{low:.2f} to {high:.2f}", 2.0, y + 0.35, SLATE, 7, dx=42)
    sheet.up([1.0], [bottom], [top], INK, 0.75)
    sheet.text("Patients", 0.25, top, SLATE, 6, "right", dx=-10, dy=-7)
    sheet.text("Hazard ratio (95% CI)", 2.0, top, SLATE, 6, dx=16, dy=-7)
    sheet.text("High dose better", 1.0, top, SLATE, 6, "right", dx=-5, dy=-7)
    sheet.text("Placebo better", 1.0, top, SLATE, 6, dx=5, dy=-7)
    return sheet.build()


def draw() -> ff.Document:
    return ff.plate(
        [ff.PlateRow([scores(), survival()], gap=0), ff.PlateRow([waterfall()]), ff.PlateRow([subgroups()])],
        width=468, row_gap=10, id="trial",
    )
