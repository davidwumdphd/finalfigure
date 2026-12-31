# Making a figure

## Lines with every reading shown

Groups are named at the ends of their lines. Repeated readings are pale dots, and the line joins
the means that `ff.summary` works out.

```python
import finalfigure as ff

readings = [  # one row per reading; normally read from a file
    {"group": group, "week": week, "score": start + slope * week + shift}
    for group, start, slope in (("Drug", 20, -1.4), ("Placebo", 20, -0.5))
    for week in range(0, 13, 2)
    for shift in (-1.1, 0.2, 0.9)
]
colors = {"Drug": "#3969AC", "Placebo": "#64748B"}
means = ff.summary("score", ["week", "group"])

plot = (
    ff.Figure(readings, id="scores")
    .size(89, 65, unit="mm")
    .checks(overlaps=True, trimmed=True)
    .add(ff.point(r=1.6, opacity=0.45), x="week", y="score", color="group")
    .add(ff.line(width=1.5), means, x="week", y="center", color="group")
    .scale(
        y=ff.linear(domain=[0, 25], ticks=[0, 5, 10, 15, 20, 25]),
        color=ff.categorical(levels=list(colors), range=list(colors.values())),
    )
    .guide(grid="x")  # horizontal gridlines only
    .guide(axis="x", title="Week of treatment")
    .guide(axis="y", title="Symptom score")
    .guide(legend="none")
)
table = ff.table(readings, means)
for group, week, mean in zip(table["group"], table["week"], table["center"]):
    if week == 12:
        plot = plot.add(
            ff.text(content=group, dx=6, align="left", fill=colors[group], weight=600),
            x=ff.val(week), y=ff.val(mean),
        )

plot.savefig("scores.pdf")
plot.savefig("scores.svg")
plot.savefig("check.png", dpi=200)
```

Room for the names is made on the right. When two lines end close together, move the names
apart with `dy`.

For error bars, add `ff.segment(cap=3)` with the same `means`, `y="low"` and `y2="high"`.
`ff.summary(..., error=...)` takes `"sd"`, `"sem"` or `"ci"`. Say in the report which one is drawn.

## Dose-response curves

The points are the readings and the curve is a four-parameter logistic fit, on a log dose axis.

```python
doses = {
    "dose": [0.01, 0.1, 1, 10, 100] * 4,
    "drug": ["LX-1"] * 10 + ["LX-2"] * 10,
    "viability": [99, 91, 52, 11, 5, 101, 88, 47, 9, 4, 100, 98, 86, 41, 13, 98, 101, 82, 45, 10],
}
response = (
    ff.Figure(doses, id="doses")
    .size(89, 65, unit="mm")
    .dose_response("dose", "viability", "drug", bottom=0)
    .guide(axis="x", title="Dose (µM)")
    .guide(axis="y", title="Viability (%)")
)
ec50 = ff.table(doses, ff.dose_response("dose", "viability", "drug", bottom=0, output="ec50"))
```

`bottom=` and `top=` hold an end of the curve at a known value. A dose of zero has no place on a
log axis; ask how to show it. Give the EC50 in the report, with the ends you held fixed.

## Survival curves

Give one row per patient: the time, and 1 for an event or 0 for a patient still event-free at
last contact. A table of times and percentages is not enough; ask for the patient rows.

```python
patients = {
    "months": [3, 7, 9, 14, 20, 24, 24, 24, 5, 11, 16, 22, 24, 24, 24, 24],
    "died": [1, 1, 1, 1, 1, 0, 0, 0, 1, 0, 1, 1, 0, 0, 0, 0],
    "arm": ["Placebo"] * 8 + ["Drug"] * 8,
}
survival = (
    ff.Figure(patients, id="survival")
    .size(89, 75, unit="mm")
    .survival("months", "died", "arm", at_risk=True)
    .scale(color=ff.categorical(levels=["Placebo", "Drug"]))
    .guide(axis="x", title="Months")
)
```

A small tick marks each time that one or more patients left the study. `at_risk=True` puts the numbers at risk below the
plot and `band=True` adds the 95% interval. No test is run; a p value has to come from the user.

## Groups of measurements

Every value as a dot, with a line at the median. Dots spread as wide as the values are dense, so
each group has the shape of its distribution. Use this before a box plot or a bar of means, which
hide two peaks and small groups. The dots suit about 40 values per group: use `r=1.4` for hundreds
and `r=1` for thousands.

```python
from random import Random

rng = Random(1)
levels = {"Control": 720, "Low dose": 510, "High dose": 260}
measured = {"arm": [], "volume": []}
for arm, middle in levels.items():
    for _ in range(40):
        measured["arm"].append(arm)
        measured["volume"].append(max(40, rng.gauss(middle, 90)))

values = (
    ff.Figure(measured, id="volumes")
    .size(89, 65, unit="mm")
    .sina("volume", "arm", list(levels))
    .guide(axis="x", title="")
    .guide(axis="y", title="Tumor volume (mm³)")
)
```

## Estimates with intervals

Whiskers first, then the estimate, then a line at no effect.

```python
ratios = {
    "group": ["All patients", "Under 65", "65 or older"],
    "ratio": [0.62, 0.58, 0.69], "low": [0.48, 0.41, 0.47], "high": [0.80, 0.82, 1.01],
}
forest = (
    ff.Figure(ratios, id="ratios")
    .size(89, 50, unit="mm")
    .add(ff.rule(dash=(3, 2), color="#64748B", width=0.75), x=ff.val(1))
    .add(ff.segment(width=1.25, ink="#3969AC"), x="low", x2="high", y="group")
    .add(ff.point(r=2.8, fill="#3969AC"), x="ratio", y="group")
    .scale(
        x=ff.log(domain=[0.35, 1.5], ticks=[0.4, 0.6, 1, 1.4], tick_labels=["0.4", "0.6", "1", "1.4"]),
        y=ff.band(ratios["group"]),
    )
    .guide(grid="none")
    .guide(axis="x", title="Hazard ratio (95% CI)")
    .guide(axis="y", title="")
)
```

## Grouped bars

Bars at the means, with error bars and every reading on top. Every layer whose data has the bars'
`color` column lines up with them. Without bars, add
`dodge="treatment"` to one layer to put the groups side by side.

```python
wells = {("LX-1", "Vehicle"): [97, 102, 95], ("LX-1", "Drug"): [58, 64, 61], ("LX-1", "Combo"): [30, 37, 34],
         ("LX-2", "Vehicle"): [94, 99, 92], ("LX-2", "Drug"): [77, 84, 80], ("LX-2", "Combo"): [55, 61, 58]}
rows = [{"line": line, "treatment": treatment, "viability": value}
        for (line, treatment), values in wells.items() for value in values]
treatments = {"Vehicle": "#64748B", "Drug": "#3969AC", "Combo": "#E68310"}
mean = ff.summary("viability", ["line", "treatment"], error="sd")
grouped = (
    ff.Figure(rows, id="viability")
    .size(89, 65, unit="mm")
    .add(ff.bar(), mean, x="line", y="center", color="treatment")
    .add(ff.segment(cap=4), mean, x="line", y="low", y2="high")
    .add(ff.point(r=1.7, fill="#FFFFFF", stroke_color="#0F172A", stroke_width=0.5, spread=True),
         x="line", y="viability")
    .scale(color=ff.categorical(levels=list(treatments), range=list(treatments.values())))
    .guide(grid="x")
    .guide(axis="x", title="")
    .guide(axis="y", title="Viability (%)")
    .guide(legend="color", title="")
)
```

`ff.bar(stack=True)` puts the groups on top of each other, and `ff.bar(stack="percent")` shows
their shares.
