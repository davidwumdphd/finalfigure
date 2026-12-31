"""Glucose over two days, with a limit (simulated)."""

from random import Random

import finalfigure as ff

rng = Random(8)
levels = [5.6]
for _ in range(48):
    levels.append(levels[-1] + 0.25 * (6.4 - levels[-1]) + rng.gauss(0, 0.7))

plot = (
    ff.Figure({"Hour": list(range(49)), "Glucose (mmol/L)": levels})
    .add(ff.line(width=1.8, ink="#4B4B8F"), x="Hour", y="Glucose (mmol/L)")
    .add(ff.rule(dash=(4, 3), color="#BE123C"), y=ff.val(7.8))
    .scale(x=ff.linear(domain=[0, 48], ticks=[0, 24, 48], tick_labels=["0", "24", "48"]))
)

plot.size(4.4, 3.4).savefig("threshold.svg")
