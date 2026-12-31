"""Four studies and their overall result, with intervals (simulated)."""

import finalfigure as ff

data = {
    "Study": ["Lisbon", "Oslo", "Quito", "Seoul", "Overall"],
    "Risk ratio": [0.83, 0.67, 0.96, 0.70, 0.77],
    "low": [0.62, 0.48, 0.71, 0.55, 0.66],
    "high": [1.12, 0.94, 1.30, 0.88, 0.89],
}

plot = (
    ff.Figure(data)
    .add(ff.segment(width=2, ink="#64748B"), x="low", x2="high", y="Study")
    .add(ff.point(r=5, fill="#BE123C"), x="Risk ratio", y="Study")
    .add(ff.rule(dash=(4, 3)), x=ff.val(1))
    .scale(y=ff.band(data["Study"]))
)

plot.size(4.4, 3.4).savefig("forest.svg")
