"""Samples from five sites (simulated)."""

import finalfigure as ff

data = {"Site": ["North", "East", "Center", "West", "South"], "Samples": [65, 54, 42, 31, 18]}

plot = ff.Figure(data).add(ff.bar(fill="#11A579"), x="Site", y="Samples").scale(x=ff.band(data["Site"]))

plot.size(4.4, 3.4).savefig("bars.svg")
