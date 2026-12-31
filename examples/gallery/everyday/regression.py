"""Response against dose, with a fitted line and its 95% confidence band (simulated)."""

from random import Random

import finalfigure as ff

rng = Random(5)
doses = [rng.uniform(1, 10) for _ in range(70)]

plot = (
    ff.Figure({
        "id": [f"p{i}" for i in range(70)],
        "Dose (mg)": doses,
        "Response": [2 + 0.55 * dose + rng.gauss(0, 0.9) for dose in doses],
    })
    .add(ff.point(r=3, fill="#3969AC"), key="id", x="Dose (mg)", y="Response")
    .regression("Dose (mg)", "Response")
)

plot.size(4.4, 3.4).savefig("regression.svg")
