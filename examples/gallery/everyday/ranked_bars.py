"""Papers from five countries (simulated)."""

import finalfigure as ff

data = {"Country": ["Norway", "Japan", "Chile", "Kenya", "India"], "Papers": [310, 260, 190, 140, 95]}

plot = ff.Figure(data).add(ff.bar(fill="#7F3C8D"), x="Papers", y="Country").scale(y=ff.band(data["Country"]))

plot.size(4.4, 3.4).savefig("ranked_bars.svg")
