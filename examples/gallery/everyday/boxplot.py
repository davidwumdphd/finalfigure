"""Recovery time under four treatments; dots are outliers (simulated)."""

from random import Random

import finalfigure as ff

rng = Random(4)
middles = {"Placebo": 14, "Low dose": 12, "High dose": 9, "Combined": 7}
rows = [(name, middle * rng.lognormvariate(0, 0.28)) for name, middle in middles.items() for _ in range(60)]

plot = (
    ff.Figure({
        "id": [f"p{i}" for i in range(len(rows))],
        "Treatment": [name for name, _ in rows],
        "Recovery (days)": [days for _, days in rows],
    })
    .boxplot("Recovery (days)", "Treatment", list(middles), key="id")
)

plot.size(4.4, 3.4).savefig("boxplot.svg")
