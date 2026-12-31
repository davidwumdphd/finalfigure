"""Points colored by a number, with a color bar (simulated)."""

from random import Random

import finalfigure as ff

rng = Random(6)
places = [(rng.gauss(0, 1), rng.gauss(0, 1)) for _ in range(500)]

plot = (
    ff.Figure({
        "East (km)": [x for x, _ in places],
        "North (km)": [y for _, y in places],
        "Distance": [(x * x + y * y) ** 0.5 for x, y in places],
    })
    .add(ff.point(r=3.5), x="East (km)", y="North (km)", color="Distance")
    .scale(color=ff.sequential(
        domain=[0, 3], range=["#1E1B4B", "#86198F", "#F97316", "#FEF3C7"],
        ticks=[0, 1, 2, 3], tick_labels=["0", "1", "2", "3"],
    ))
)

plot.size(4.4, 3.4).savefig("color_scale.svg")
