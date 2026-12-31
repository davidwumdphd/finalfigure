"""Mean pain score over eight weeks, with intervals (simulated)."""

import finalfigure as ff

means = [7.1, 6.0, 4.8, 4.1, 3.9]
data = {
    "Week": [0, 2, 4, 6, 8],
    "Pain score": means,
    "low": [mean - 0.5 for mean in means],
    "high": [mean + 0.5 for mean in means],
    "arm": ["Drug"] * 5,
}

plot = (
    ff.Figure(data)
    .add(ff.segment(width=1.5, ink="#64748B"), x="Week", y="low", y2="high")
    .add(ff.line(width=2), x="Week", y="Pain score", color="arm")
    .add(ff.point(r=4), x="Week", y="Pain score", color="arm")
    .scale(x=ff.linear(domain=[-0.5, 8.5], ticks=[0, 4, 8], tick_labels=["0", "4", "8"]))
    .guide(legend="none")
)

plot.size(4.4, 3.4).savefig("error_bars.svg")
