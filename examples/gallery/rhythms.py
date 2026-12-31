"""Simulated wearable data: activity around the clock by month, and heart rate by month."""

from __future__ import annotations

import math

import finalfigure as ff

from sheet import DUSK, INK, SLATE, Sheet, axis, bump, mix

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def season(month: float) -> float:
    """-1 in midwinter, 1 in midsummer."""
    return -math.cos(2 * math.pi * (month + 0.5) / 12)


def clock() -> ff.FigureBuilder:
    inner, ring = 27.0, 6.15
    sheet = Sheet("clock", 236, 262, frame=(6, 6, 20, 18), x=axis(-112, 112, []), y=axis(-112, 112, []), axes="")
    slots = 96
    step = 2 * math.pi / slots
    # Largest ring first, so each smaller one covers the middle of the last.
    for month in reversed(range(12)):
        warm = season(month)
        shades = []
        for slot in range(slots):
            hour = 24 * (slot + 0.5) / slots
            wake, sleep = 6.9 - 0.8 * warm, 22.3 + 0.7 * warm
            awake = 1 / (1 + math.exp(-(hour - wake) * 2.6)) - 1 / (1 + math.exp(-(hour - sleep) * 2.2))
            level = 0.05 + awake * (
                0.27 + 0.34 * bump(hour, 8.2 - 0.5 * warm, 1.0) + 0.16 * bump(hour, 12.6, 0.9)
                + (0.46 + 0.16 * warm) * bump(hour, 18.0 + 0.9 * warm, 1.5)
            ) + 0.014 * math.sin(slot * 2.7 + month * 1.9)
            shades.append(mix(DUSK, level * 1.02))
        sheet.arcs([0] * slots, [0] * slots, [step * i for i in range(slots)], [step * (i + 1.04) for i in range(slots)],
                   shades, inner + ring * (month + 1))
    sheet.points([0], [0], "#FFFFFF", inner)
    edge = inner + ring * 12
    for hour in range(0, 24, 3):
        turn = 2 * math.pi * hour / 24
        reach = (edge + 1.5, edge + 5)
        sheet.line([r * math.sin(turn) for r in reach], [r * math.cos(turn) for r in reach], SLATE, 0.75)
    for hour, label in ((0, "Midnight"), (6, "6 AM"), (12, "Noon"), (18, "6 PM")):
        turn, tilt = 2 * math.pi * hour / 24, {6: 90, 18: -90}.get(hour, 0)
        sheet.text(label, 0, 0, INK, 7, "center", 600, dx=(edge + 11) * math.sin(turn), dy=-(edge + 11) * math.cos(turn), angle=tilt)
    sheet.text("Dec", 0, 0, INK, 6, "center", 600, dy=5)
    sheet.text("outside", 0, 0, SLATE, 6, "center", dy=12)
    sheet.text("Jan", 0, 0, INK, 6, "center", 600, dy=-11)
    sheet.text("inside", 0, 0, SLATE, 6, "center", dy=-4)
    return sheet.build()


def ridges() -> ff.FigureBuilder:
    xs = [44 + 0.5 * i for i in range(125)]
    ticks = [50, 60, 70, 80, 90, 100]
    sheet = Sheet(
        "ridges", 204, 262, frame=(26, 8, 6, 30), x=axis(44, 106, ticks), y=axis(-0.15, 13.6, []),
        x_title="Heart rate (beats per minute)", axes="x",
    )
    sheet.up(ticks, [-0.15] * len(ticks), [13.0] * len(ticks), "#EEF2F7", 0.5)
    for month in range(12):
        base, warm = 11 - month, season(month)
        rest, active = 59.5 - 2.8 * warm, 81 + 5.5 * warm
        curve = [1.62 * bump(x, rest, 4.6) + (0.72 + 0.34 * warm) * bump(x, active, 7.6 + warm) + 0.10 * bump(x, 70, 6) for x in xs]
        color = mix(DUSK, 0.30 + 0.27 * (warm + 1))
        sheet.area(xs, [base] * len(xs), [base + c for c in curve], color, 0.88)
        sheet.line(xs, [base + c for c in curve], "#FFFFFF", 1.0)
        sheet.text(MONTHS[month], 44, base + 0.18, INK, 7, "right", dx=-5)
    return sheet.build()


def draw() -> ff.Document:
    return ff.plate([ff.PlateRow([clock(), ridges()], gap=0)], width=468, id="rhythms")
