"""Emergency visits by hour (simulated)."""

import finalfigure as ff

visits = [3, 3, 3, 3, 4, 5, 8, 13, 21, 31, 39, 43, 40, 31, 22, 14, 12, 16, 25, 29, 24, 14, 7, 4, 3]

plot = ff.Figure({"Hour": list(range(25)), "Visits": visits}).add(ff.area(fill="#008695"), x="Hour", y="Visits")

plot.size(4.4, 3.4).savefig("area.svg")
