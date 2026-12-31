"""Growth in three groups (simulated)."""

import finalfigure as ff

rates = {"Control": 1.12, "Low dose": 1.27, "High dose": 1.41}
days = range(11)

plot = (
    ff.Figure({
        "Day": [day for _ in rates for day in days],
        "Relative growth": [rate**day for rate in rates.values() for day in days],
        "Group": [name for name in rates for _ in days],
    })
    .add(ff.line(width=2.5), x="Day", y="Relative growth", color="Group")
    .scale(
        x=ff.linear(domain=[0, 10], ticks=[0, 5, 10], tick_labels=["0", "5", "10"]),
        color=ff.categorical(levels=list(rates), range=["#94A3B8", "#F97316", "#BE123C"]),
    )
)

plot.size(4.4, 3.4).savefig("lines.svg")
