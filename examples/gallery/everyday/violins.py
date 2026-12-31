"""Test scores at three ages (simulated)."""

from random import Random

import finalfigure as ff

rng = Random(4)
ages = {"Young": (4, 0.2), "Middle": (5.5, 1.1), "Old": (6.5, 0.5)}
rows = [(age, rng.gauss(mean + rng.choice((-1, 1)) * split, 0.7)) for age, (mean, split) in ages.items() for _ in range(150)]

plot = (
    ff.Figure({"Age": [age for age, _ in rows], "Score": [score for _, score in rows]})
    .violin("Score", "Age", list(ages))
    .scale(y=ff.linear(domain=[0, 10], ticks=[0, 5, 10], tick_labels=["0", "5", "10"]))
    .frame(left=40, right=12, top=12, bottom=40)
    .guide(axis="x", title="Age")
    .guide(axis="y", title="Score")
)

plot.size(4.4, 3.4).savefig("violins.svg")
