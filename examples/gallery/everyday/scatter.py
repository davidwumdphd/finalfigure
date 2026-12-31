"""Three species of penguin (simulated)."""

from random import Random

import finalfigure as ff

rng = Random(1)
centers = {"Adelie": (39, 18.3), "Chinstrap": (49, 18.4), "Gentoo": (47.5, 15)}
species = [name for name in centers for _ in range(60)]

plot = ff.Figure({
    "Species": species,
    "Bill length (mm)": [rng.gauss(centers[name][0], 2.4) for name in species],
    "Bill depth (mm)": [rng.gauss(centers[name][1], 0.9) for name in species],
}).add(ff.point(r=3), x="Bill length (mm)", y="Bill depth (mm)", color="Species")

plot.size(4.4, 3.4).savefig("scatter.svg")
