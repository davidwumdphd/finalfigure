"""Growth against rain at four sites, one panel each (simulated)."""

from random import Random

import finalfigure as ff

rng = Random(7)
slopes = {"Coast": 0.4, "Desert": 0.1, "Forest": 0.9, "Hills": 0.6}
rows = [(site, rng.uniform(1, 10), rng.gauss(2, 0.8)) for site in slopes for _ in range(40)]

plot = (
    ff.Figure({
        "id": [f"p{i}" for i in range(len(rows))],
        "Site": [site for site, _, _ in rows],
        "Rain (cm)": [rain for _, rain, _ in rows],
        "Growth (cm)": [base + slopes[site] * rain for site, rain, base in rows],
    })
    .add(ff.point(r=2.6), key="id", x="Rain (cm)", y="Growth (cm)", color="Site")
    .facet("Site", cols=2)
    .guide(legend="none")
)

plot.size(4.4, 3.4).savefig("facets.svg")
