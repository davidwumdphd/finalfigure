"""Recovery time under four treatments, 40 patients each (simulated)."""

from random import Random

import finalfigure as ff

rng = Random(4)
rows = [(name, middle * rng.lognormvariate(0, 0.27))
        for name, middle in (("Placebo", 14), ("Low dose", 12), ("Combined", 7)) for _ in range(40)]
# Half of the high-dose patients respond, which a box plot would hide.
rows += [("High dose", rng.gauss(6, 0.9) if i % 2 else rng.gauss(13, 1.1)) for i in range(40)]

plot = (
    ff.Figure({
        "Treatment": [name for name, _ in rows],
        "Recovery (days)": [days for _, days in rows],
    })
    .sina("Recovery (days)", "Treatment", ["Placebo", "Low dose", "High dose", "Combined"])
)

plot.size(4.4, 3.4).savefig("sina.svg")
