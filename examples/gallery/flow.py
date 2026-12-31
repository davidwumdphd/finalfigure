"""Simulated patients moving between care settings after arriving at a hospital."""

from __future__ import annotations

import finalfigure as ff

from sheet import BLUE, CRIMSON, GREEN, INK, ORANGE, PURPLE, SLATE, Sheet, axis, mix

STAGES = ["Arrival", "Day 1", "Day 3", "Day 7", "Day 30"]
STATES = {
    "Emergency": ORANGE, "Ward": BLUE, "Intensive care": CRIMSON,
    "Rehabilitation": PURPLE, "Home": GREEN, "Died": "#475569",
}
START = {"Emergency": 1000.0}
MOVES = [
    {("Emergency", "Ward"): 0.52, ("Emergency", "Intensive care"): 0.17, ("Emergency", "Home"): 0.29, ("Emergency", "Died"): 0.02},
    {("Ward", "Ward"): 0.56, ("Ward", "Intensive care"): 0.09, ("Ward", "Home"): 0.27, ("Ward", "Rehabilitation"): 0.08,
     ("Intensive care", "Intensive care"): 0.62, ("Intensive care", "Ward"): 0.27, ("Intensive care", "Died"): 0.11},
    {("Ward", "Ward"): 0.27, ("Ward", "Home"): 0.47, ("Ward", "Rehabilitation"): 0.22, ("Ward", "Intensive care"): 0.04,
     ("Intensive care", "Intensive care"): 0.33, ("Intensive care", "Ward"): 0.45, ("Intensive care", "Died"): 0.22,
     ("Rehabilitation", "Rehabilitation"): 0.7, ("Rehabilitation", "Home"): 0.3},
    {("Ward", "Home"): 0.66, ("Ward", "Rehabilitation"): 0.27, ("Ward", "Died"): 0.07,
     ("Intensive care", "Home"): 0.18, ("Intensive care", "Rehabilitation"): 0.50, ("Intensive care", "Died"): 0.32,
     ("Rehabilitation", "Home"): 0.62, ("Rehabilitation", "Rehabilitation"): 0.38},
]
GAP = 34
BAR = 0.05


def draw() -> ff.FigureBuilder:
    counts, flows = [START], []
    for moves in MOVES:
        # People who are home or have died stay there.
        rates = {**moves, ("Home", "Home"): 1.0, ("Died", "Died"): 1.0}
        step = {(a, b): counts[-1][a] * rate for (a, b), rate in rates.items() if a in counts[-1]}
        flows.append(step)
        arrived = {state: sum(n for (_, b), n in step.items() if b == state) for state in STATES}
        counts.append({state: n for state, n in arrived.items() if n})
    tops = []
    for stage in counts:
        at, spots = 500 + GAP * (len(stage) - 1) / 2, {}
        for state in stage:
            spots[state] = at
            at -= stage[state] + GAP
        tops.append(spots)
    high = max(max(spots.values()) for spots in tops)
    sheet = Sheet("flow", 468, 268, frame=(12, 74, 24, 4), x=axis(0, 4.05, []), y=axis(-high - 4, high + 4, []), axes="")
    ease = [i / 80 for i in range(81)]
    for i, step in enumerate(flows):
        leave, enter = dict(tops[i]), dict(tops[i + 1])
        for a in STATES:
            for b in STATES:
                if (a, b) not in step:
                    continue
                n, y0, y1 = step[a, b], leave[a], enter[b]
                leave[a] -= n
                enter[b] -= n
                curve = [y0 + (y1 - y0) * (t * t * (3 - 2 * t)) for t in ease]
                xs = [i + BAR + (1 - BAR) * t for t in ease]
                # Shade each ribbon from where it starts to where it goes.
                sheet.shade(xs, [c - n for c in curve], curve, [mix(("#FFFFFF", STATES[state]), 0.42) for state in (a, b)])
    for i, (stage, spots) in enumerate(zip(counts, tops, strict=True)):
        first, last = i == 0, i == len(counts) - 1
        sheet.rects([i] * len(stage), [i + BAR] * len(stage), [spots[s] - stage[s] for s in stage], [spots[s] for s in stage],
                    [STATES[s] for s in stage])
        sheet.text(STAGES[i], i + (0 if first else BAR / 2), high + 4, INK, 8, "left" if first else "center", 600, dy=-14)
        for state, n in stage.items():
            if last or n > 55:
                middle = spots[state] - n / 2
                sheet.text(state, i + BAR, middle, INK, 7, weight=600, dx=5, dy=-4)
                sheet.text(f"{n / 10:.0f}%", i + BAR, middle, SLATE if last else INK, 7, dx=5, dy=5)
    return sheet.build()
