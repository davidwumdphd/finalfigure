"""Waiting times of 800 patients (simulated)."""

from random import Random

import finalfigure as ff

rng = Random(2)
waits = {"Wait (minutes)": [rng.gammavariate(4, 6) for _ in range(800)]}

plot = ff.Figure(waits).add(
    ff.rect_xy(fill="#E68310", corner_radius=2, round_end="y2"),
    ff.bin("Wait (minutes)", width=4),
    x="bin_start", x2="bin_end", y="zero", y2="count",
)

plot.size(4.4, 3.4).savefig("histogram.svg")
