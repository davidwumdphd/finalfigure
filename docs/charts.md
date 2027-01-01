# Charts

Run any example on its own. Each one includes the data and saves the plot shown below it
as an SVG file in the current folder. Open the file in a browser to see the result.

## What is worked out for you

Give a figure its data and one or more layers. A column name such as `x="time"` refers to the data,
just like `x=ff.field("time")`. Use `ff.val()` for a constant. finalfigure chooses what you leave out.

- **Axis ranges** cover every layer, with room for the marks, and end on round numbers.
- **Ticks, tick labels and axis titles** come from the range and the column names. Numbers
  that would touch are thinned; category names that would touch raise an error.
- **Categories** come from text columns: one band for each value, in alphabetical order or
  in the order of a pandas categorical column. Text that is all numbers is read as numbers, so
  `"01"` and `"1"` are one place. For codes like these, set `ff.band([...])` as the scale.
- **Colors and a legend** appear when a layer has a `color` column. The names go in a row above
  the plot, or at the right when they do not fit. Groups follow the same order as categories,
  and numbers are ordered by size.
- **The plot area** fills the page around the axes, the legend and any overhanging labels.
- **The size** is 6.5 by 4.5 inches.

Set any of these yourself with `.size()`, `.scale()`, `.guide()` and `.frame()`, which takes
the four margins in points. What you set is exact. A range you give is not widened, and data
outside it raises an error. To crop that data at the plot area instead, set the frame too. Bars,
histograms and the height of an area are never cropped. Layers can be combined in any order, and later layers are drawn on
top. Add bars before the dots and labels that go on them: a mark that would lie entirely behind a
solid bar is refused, and so is a label that would lie partly behind one.

A column holds all text, all numbers or all dates. Missing values in a column the figure uses
raise an error, so drop or fill them first.

finalfigure raises an error instead of drawing anything off the page. When it chooses the
layout, it also raises one instead of drawing a mark over axis text, or text over text. With
your own scales and frame, or with `ff.direct_labels`, add `.checks(overlaps=True)` to find text over
text. A label you place with `ff.text()` stays where you put it, even over a mark.

## Scatter

For a scatterplot, map the two coordinates to `x` and `y`. Map `color` to a text column
to give each group its own color and add a legend.

```python
import finalfigure as ff

data = {
    "x": [1.0, 2.0, 3.0, 4.0],
    "y": [0.3, 0.7, 0.5, 0.9],
    "group": ["A", "A", "B", "B"],
}
scatter = ff.Figure(data).add(ff.point(), x="x", y="y", color="group")
scatter.savefig("scatter.svg")
```

![Four points colored by group, with A and B in the legend](../site/img/charts/scatter.svg)

To change the legend position for these groups, use
`scatter.guide(legend="color", orient="right")` or set `orient="top"`.
For a single color, use `ff.point(fill="#2563eb")` and omit `color="group"`.

### Numeric color scale

Map a number to a color scale to show a continuous range.

```python
import finalfigure as ff

data = {
    "x": [1.0, 2.0, 3.0, 4.0],
    "y": [0.3, 0.7, 0.5, 0.9],
    "intensity": [0.0, 0.35, 0.7, 1.0],
}
heat = (
    ff.Figure(data)
    .add(ff.point(), x="x", y="y", color="intensity")
    .scale(
        color=ff.sequential(
            domain=[0, 1],
            range=["#eff6ff", "#1d4ed8"],
            ticks=[0, 0.5, 1],
            tick_labels=["low", "middle", "high"],
        )
    )
    .guide(legend="color", title="Intensity")
)
heat.savefig("intensity.svg")
```

![Points shaded from light to dark blue as intensity increases](../site/img/charts/intensity.svg)

The numeric color bar stays on the right. Set its labels with `tick_labels` on the scale.
Values outside the color range take the color at its nearest end. `.guide(legend="none")`
removes a color bar or a legend, and `.guide(grid="x")` removes the vertical gridlines.

### Marker shapes

A point can have any closed shape with straight sides. Write it as an SVG path of `M`, `L` and
`Z` steps from -1 to 1, and the radius scales it.

```python
import finalfigure as ff

data = {"x": [1, 2, 3, 4], "y": [0.3, 0.7, 0.5, 0.9]}
diamonds = ff.Figure(data).add(
    ff.point(r=4, shape="M 0 -1 L 1 0 L 0 1 L -1 0 Z"),
    x="x", y="y",
)
diamonds.savefig("diamonds.svg")
```

![The four observations drawn as diamonds](../site/img/charts/diamonds.svg)

## Line

The example saves the line with points. Use `with_target.savefig("target.svg")` for a
dashed reference line instead.

```python
import finalfigure as ff

trend = ff.Figure(
    {
        "time": [0, 1, 2, 0, 1, 2],
        "response": [1.0, 2.5, 4.0, 1.5, 2.0, 3.0],
        "series": ["Control"] * 3 + ["Treatment"] * 3,
    }
)
lines = trend.add(ff.line(), x="time", y="response", color="series")
lines_with_points = lines.add(ff.point(), x="time", y="response", color="series")
with_target = lines.add(ff.rule(dash=(4, 2), color="#dc2626"), y=ff.val(3.5))
lines_with_points.savefig("line.svg")
```

![Two series with a point at each measurement and lines joining the points](../site/img/charts/line.svg)

Each line runs from left to right. Over horizontal bars, or through a summary of each category on y,
it runs down the categories instead. With other categories on y you are asked for `order` if the two
would differ. Map `order` to a column to draw the points in that column's sequence. `ff.rule()`
draws one reference line across the plot: horizontal with `y=ff.val(...)`, vertical with
`x=ff.val(...)`.

### Dates and log scales

The example saves the date axis. Use `viral_load.savefig("viral-load.svg")` to see a logarithmic y-axis.

```python
import finalfigure as ff

dates = {
    "date": ["2024-01-01", "2024-02-01", "2024-03-01"],
    "value": [0.35, 0.5, 0.65],
}
monthly = ff.Figure(dates).add(ff.line(), x="date", y="value")
viral_load = (
    ff.Figure({"week": [0, 2, 4, 8], "copies": [200000, 9000, 700, 40]})
    .add(ff.line(), x="week", y="copies")
    .scale(y=ff.log())
)
monthly.savefig("dates.svg")
```

![A line through the January, February and March observations](../site/img/charts/dates.svg)

A column of dates gets a date axis, except under bars, where each date is a category until you add
`.scale(x=ff.temporal())`. Dates can be Python or pandas dates, or text such as
`2024-01-31` or `2024-01-31T06:00`. `ff.log()` works on either axis and needs values above zero.
On a log axis, violins and `.sina()` dots take their shape from the logarithms. Box plots and fitted
lines use the values themselves; to use the logarithms, put them in a column of their own.

Both choose their own range and ticks. To set them yourself, use `ff.temporal(...)` or `ff.log(...)`:

```python
import finalfigure as ff

costs = (
    ff.Figure({"cost": [2, 20, 200], "score": [0.4, 0.62, 0.84]})
    .add(ff.point(), x="cost", y="score")
    .scale(x=ff.log(
        domain=[1, 1000], ticks=[1, 10, 100, 1000],
        minor_ticks=[2, 5, 20, 50, 200, 500],
    ))
)
costs.savefig("log.svg")
```

![Cost on a logarithmic axis with unlabeled minor ticks](../site/img/charts/log.svg)

`minor_ticks` are drawn without labels.

## Area

```python
import finalfigure as ff

area = ff.Figure({"time": [0, 1, 2, 3], "value": [1.5, 3.0, 2.5, 4.0]}).add(
    ff.area(fill="#2563eb"), x="time", y="value"
)
area.savefig("area.svg")
```

![An area filled from the line down to zero](../site/img/charts/area.svg)

The area reaches down to `baseline`, which is 0 unless you set it.

### Confidence bands

With a `color` column, an area draws one band per group in the group's color. A pale area
shows the interval and a line shows the estimate.

```python
import finalfigure as ff

bands = (
    ff.Figure(
        {
            "week": [0, 4, 8, 12] * 2,
            "arm": ["Placebo"] * 4 + ["Drug"] * 4,
            "score": [9.8, 9.3, 9.0, 8.8, 9.9, 7.6, 5.9, 4.8],
            "low": [9.2, 8.6, 8.2, 7.9, 9.3, 6.9, 5.1, 3.9],
            "high": [10.4, 10.0, 9.8, 9.7, 10.5, 8.3, 6.7, 5.7],
        }
    )
    .size(3.25, 2.5, unit="in")
    .add(ff.area(fill_opacity=0.2), x="week", y="low", y2="high", color="arm")
    .add(ff.line(), x="week", y="score", color="arm")
    .guide(axis="x", title="Week")
    .guide(axis="y", title="Symptom score")
)
bands.savefig("bands.svg")
```

![Two symptom score curves with shaded confidence bands](../site/img/charts/bands.svg)

## Bar

The example saves vertical bars in a specified order. Use `across.savefig("across.svg")` for horizontal bars.

```python
import finalfigure as ff

totals = ff.Figure({"visit": ["Control", "Treatment", "Follow-up"], "value": [2.0, 5.0, 3.5]})
upright = totals.add(ff.bar(fill="#2563eb"), x="visit", y="value")
across = totals.add(ff.bar(fill="#2563eb"), x="value", y="visit")
in_order = upright.scale(x=ff.band(["Control", "Treatment", "Follow-up"]))
in_order.savefig("bar.svg")
```

![Bars in the specified order of Control, Treatment and Follow-up](../site/img/charts/bar.svg)

`ff.band([...])` sets the order, and also makes categories
out of numbers. To slant long names, use `.guide(axis="x", label_angle=-45)`. On the y axis,
`\n` breaks a name over two lines, centered on the tick;
`.guide(axis="y", multiline_align="first")` puts the first line there instead.

A bar fills 80% of its band unless you set `size` in points. With `ff.linear()` or `ff.temporal()`
on x, it is one unit or one day wide, or less where bars are closer together. The corners at the value end
have a 2 pt radius. Use `corner_radius=0` to make them square.

### Rectangles

Use `ff.rect_xy()` when both the width and the height come from the data. Each row gives
two opposite corners, (`x`, `y`) and (`x2`, `y2`). The corners are square unless you set
`corner_radius`.

```python
import finalfigure as ff

bounds = {
    "left": [1, 4, 7], "right": [3, 6, 9],
    "low": [2, 4, 3], "high": [5, 8, 7],
}
plot = (
    ff.Figure(bounds)
    .size(3.5, 2.5, unit="in")
    .add(ff.rect_xy(fill="#3969AC"),
         x="left", x2="right", y="low", y2="high")
    .scale(y=ff.linear(domain=[0, 10]))
    .guide(axis="x", title="Time")
    .guide(axis="y", title="Range")
)
plot.savefig("rectangles.svg")
```

![Three rectangles spanning different time intervals and ranges](../site/img/charts/rectangles.svg)

### Groups and stacks

A `color` column that splits each category draws its bars side by side. `ff.bar(stack=True)`
puts them on top of each other, and `stack="percent"` makes every stack add up to 100.
This example saves the percentages. Change `shares` in the last line to `side_by_side` or `stacked`
to see the counts.

```python
import finalfigure as ff

cells = ff.Figure(
    {
        "site": ["Blood", "Blood", "Lung", "Lung", "Tumor", "Tumor"],
        "cell": ["T cell", "B cell"] * 3,
        "count": [420, 160, 310, 240, 180, 90],
    }
)
side_by_side = cells.add(ff.bar(), x="site", y="count", color="cell")
stacked = cells.add(ff.bar(stack=True), x="site", y="count", color="cell")
shares = cells.add(ff.bar(stack="percent"), x="site", y="count", color="cell")
shares.savefig("stacked.svg")
```

![T cell and B cell shares in three stacks, each totaling 100 percent](../site/img/charts/stacked.svg)

Two bars stay at one place when one points up and the other down, unless their error bars would
overlap. When bars do sit side by side, every other layer follows them. Each point, interval, line or
band goes to the bar of its own group, whatever its color. A layer whose data does not have the bars'
color column, such as one mean for each site, stays in the middle. Without bars, marks of several
colors stay at one place until you set `dodge` on one of them, as in
`.add(ff.point(), x="visit", y="score", color="arm", dodge="arm")`. The other layers then follow it.

A dot, line or error bar on a bar of about its own color, or a dark one on a dark bar, gets a thin
white edge, so that it shows. A pale one on a pale bar gets a dark edge. Text and hollow dots there
raise an error. Give text a color that shows, and use filled dots.

Stacked bars stand on each other, so an interval or dot at a group's own value would be in the wrong
part. That raises an error. Draw the bars side by side, or add the values up in the order the bars
are stacked: from the last name in the legend up, or from the first name rightward when the bars lie
on their side. A total for the whole bar is fine as it is.

A line without a color over side-by-side groups is drawn once for each group. To join paired
samples, from the control to the treated dot of one category, map `detail` to a column with one
name for each pair.

### Error bars from raw readings

`ff.summary()` turns repeated readings into one row per group, with the columns `center`,
`low`, `high` and `n`. The error is the SEM unless you ask for `"sd"`, `"ci"` (95%),
`"iqr"` or `"range"`. Say which one in the caption.

Use `ff.point(spread=True)` to separate overlapping readings within each category. The dots
move along the categorical axis. This also works with the named groups of a box or sina plot.
When the axes hold numbers or dates, name the axis along which dots may move.

- With weeks on x, use `ff.point(spread="x")` to keep the measured y values exact.
- With weeks on y, use `ff.point(spread="y")` to keep the measured x values exact.
- To keep both coordinates exact, use `ff.point()`.

Weeks 0, 1 and 52 keep their proportional spacing on a number axis. Use
`.scale(y=ff.band([0, 1, 52]))` only if you want three equally spaced categories.
If an older saved figure with `spread=True` asks for a direction, choose it in the source
and save again. The earlier default for two number axes was `"x"`.

At a limit you set, dots move inward. They can still overlap if there is too little room.
Lines, error bars and other points drawn from the same rows move with their dots, so
`ff.line()` with `detail="patient"` still joins each patient's own dots.

```python
import finalfigure as ff

readings = {
    "arm": ["Vehicle"] * 6 + ["Drug"] * 6,
    "response": [2.1, 2.4, 1.9, 2.2, 2.6, 2.0, 4.8, 5.2, 4.1, 5.6, 4.9, 5.1],
}
summary = ff.summary("response", "arm", error="sd")
with_readings = (
    ff.Figure(readings)
    .add(ff.bar(fill="#93c5fd"), summary, x="arm", y="center")
    .add(ff.segment(cap=8), summary, x="arm", y="low", y2="high")
    .add(ff.point(r=2, fill="#1e3a8a", spread=True), x="arm", y="response")
    .scale(x=ff.band(["Vehicle", "Drug"]))
)
with_readings.savefig("readings.svg")
```

![Six observations per group over bars showing the means, with standard deviation error bars](../site/img/charts/readings.svg)

For two columns, such as dose and day, give both: `ff.summary("response", ["day", "arm"])`.
For titers and other log-scale values, `center="geomean"` works on their logs.

### Error bars you have computed

Give the ends of each interval in two columns. `ff.segment(cap=6)` adds a cap to each end.

```python
import finalfigure as ff

error_bars = (
    ff.Figure(
        {
            "arm": ["Placebo", "Low dose", "High dose"],
            "change": [2.0, 3.6, 5.1],
            "low": [1.4, 2.9, 4.3],
            "high": [2.6, 4.3, 5.9],
        }
    )
    .size(3.25, 2.5, unit="in")
    .add(ff.bar(fill="#93c5fd"), x="arm", y="change")
    .add(ff.segment(), x="arm", y="low", y2="high")
    .scale(x=ff.band(["Placebo", "Low dose", "High dose"]))
    .guide(axis="x", title="")
    .guide(axis="y", title="Change in score")
)
error_bars.savefig("error-bars.svg")
```

![Three bars with intervals drawn from the supplied lower and upper limits](../site/img/charts/error-bars.svg)

### Values and brackets

`ff.text(content=...)` draws one label. Its letters stand on the `y` you give,
moved by `dx` and `dy` in points. To print a column of values beside a plot, map
`text` and `y` as in [Estimates and intervals](#estimates-and-intervals).

In `ff.sig_bracket()`, `hook` sets the length of the ends in axis units by default.
Use `ff.sig_bracket(hook=5, hook_unit="pt", offset_pt=12)` to keep the ends 5 points
long when the plot resizes. This moves a vertical bracket 12 points right of its
`x` position or a horizontal bracket 12 points above its `y` position. Use a negative
offset to move the other way. The ends stay aligned with the rows or columns you name.

Automatic layout leaves room for brackets above and to the right of the plot.
Leave room yourself on the left or below, or on all sides if you set `.frame()`.
With `hook_unit="pt"` or a nonzero `offset_pt`, finalfigure reports which label a
bracket crosses. Adjust `offset_pt`, shorten the hooks or move the label.

```python
import finalfigure as ff

values = {"arm": ["Placebo", "Drug"], "responders": [31, 62]}
labeled = (
    ff.Figure(values)
    .size(2.4, 2.5, unit="in")
    .add(ff.bar(fill="#93c5fd"), x="arm", y="responders")
    .scale(x=ff.band(values["arm"]))
    .guide(axis="y", title="Responders (%)")
    .add(ff.sig_bracket(hook=2, text="P = 0.003", text_dy=-3), x=ff.val("Placebo"), x2=ff.val("Drug"), y=ff.val(75))
)
for arm, percent in zip(values["arm"], values["responders"]):
    labeled = labeled.add(ff.text(content=f"{percent}%", dy=-3), x=ff.val(arm), y=ff.val(percent))
labeled.savefig("brackets.svg")
```

![Two bars with percentage labels and a bracket above them](../site/img/charts/brackets.svg)

## Estimates and intervals

This example saves a forest plot. Use `over_time.savefig("time.svg")` to see the same
estimates over time.

`ff.segment()` draws an interval you have already computed: up and down with `y` and `y2`,
or across with `x` and `x2`.

```python
import finalfigure as ff

estimates = ff.Figure(
    {
        "outcome": ["Safety", "Access", "Quality"],
        "week": [0, 4, 8],
        "lower": [-0.4, 0.1, 0.8],
        "upper": [0.5, 0.9, 1.8],
        "estimate": [0.1, 0.5, 1.2],
    }
)
forest = (
    estimates.add(ff.rule(dash=(4, 2), color="#dc2626"), x=ff.val(0))
    .add(ff.segment(width=2, ink="#64748b"), x="lower", x2="upper", y="outcome")
    .add(ff.point(fill="#2563eb"), x="estimate", y="outcome")
)
over_time = (
    estimates.add(ff.segment(width=2, ink="#64748b"), x="week", y="lower", y2="upper")
    .add(ff.line(ink="#2563eb"), x="week", y="estimate")
    .add(ff.point(fill="#2563eb"), x="week", y="estimate")
)
with_values = forest.add(ff.text(format=".2f", align="right"), y="outcome", text="estimate")
forest.savefig("intervals.svg")
```

![Three estimates with horizontal intervals and a dashed line at zero](../site/img/charts/intervals.svg)

Use `with_values.savefig("values.svg")` to print an estimate beside each interval.
Map the same `y` column and omit `x`.
Each additional text layer without `x` gets a column to the right of the previous one.
The widest formatted value sets the column width. If you set the frame yourself,
leave room in the right margin for the columns and any legend.

## Distributions and fits

Draw a histogram, sina plot, box plot, violin plot or fitted line from the same measurements.
This example saves the sina plot. To see another result, change the last line to
`histogram.savefig("histogram.svg")` or use any of the other plot names.

```python
from random import Random

import finalfigure as ff

rng = Random(1)
measured = ff.Figure({
    "patient": list(range(80)),
    "arm": ["Placebo"] * 40 + ["Drug"] * 40,
    "dose": [rng.uniform(1, 10) for _ in range(80)],
    "days": [rng.gauss(12, 2) for _ in range(40)] + [rng.gauss(8, 2) for _ in range(40)],
})

histogram = measured.hist("days", width=1)
values = measured.sina("days", "arm", ["Placebo", "Drug"])
boxes = measured.boxplot("days", "arm", ["Placebo", "Drug"])
violins = measured.violin("days", "arm", ["Placebo", "Drug"])
fit = measured.add(ff.point(), x="dose", y="days").regression("dose", "days")
values.savefig("sina.svg")
```

![Individual measurements spread by density in two groups, with median lines](../site/img/charts/sina.svg)

To compare groups, start with `.sina(...)`. It draws every value, with a line at the median. Dots
spread as wide as the values are dense, so each group has the shape of its distribution, and two
peaks or a few far values stay visible. Rings, lines and error bars drawn from the same rows go to
their dots. The dots suit about 40 values per group. Use `r=1.4` for hundreds of values and `r=1`
for thousands. `fill` sets their color.

The bars of a histogram start at a multiple of `width`, or at `start`, and hold every value up to
the next bar. The last one also holds its right edge. When each value fills a bar of its own, as
scores do at `width=1`, the bars are centered on the values. Add a reference line with
`ff.rule()` after `.hist()` so the bars don't cover it.

A box plot shows only a summary. A box spans the middle half of the values, with a line at the
median. Whiskers reach the furthest values within 1.5 box lengths, and small dots show the rest.
Set the color with `fill` and the outline of the box with `stroke_width`.

`.regression(...)` fits one line to all the points, even when they are colored by group. For a line
in each group, fit each group's rows in a figure of its own.

### Box plot with every point

Name the same groups on x, and let `spread=True` move the points apart. The box plot also
draws its own dots for points beyond the whiskers. A whisker reaches the last value within 1.5
box heights of the box; `whisker=100` makes that 100, which takes in every value of most data.

```python
import finalfigure as ff

scores = {
    "arm": ["Placebo"] * 6 + ["Drug"] * 6,
    "score": [4.1, 5.2, 5.8, 6.3, 7.0, 7.9, 2.0, 2.9, 3.3, 4.0, 4.6, 5.5],
}
boxes_with_points = (
    ff.Figure(scores)
    .size(2.6, 2.5, unit="in")
    .boxplot("score", "arm", ["Placebo", "Drug"], whisker=100)
    .add(ff.point(r=2, fill="#1e3a8a", spread=True), x="arm", y="score")
    .guide(axis="x", title="")
    .guide(axis="y", title="Score")
)
boxes_with_points.savefig("boxplot.svg")
```

![Box plots overlaid with all six scores in each group](../site/img/charts/boxplot.svg)

## Survival curves

Give each patient's follow-up time, and 1 or `True` if the event happened or 0 or `False`
if follow-up ended first. The curve is the Kaplan-Meier estimate, with a tick at each time that
one or more patients were censored.

```python
from random import Random

import finalfigure as ff

rng = Random(5)
patients = []
for arm, monthly_risk in (("Placebo", 0.09), ("Drug", 0.045)):
    for _ in range(90):
        death, end = rng.expovariate(monthly_risk), rng.uniform(8, 36)
        patients.append({"arm": arm, "months": min(death, end), "died": death <= end})

survival_curves = (
    ff.Figure(patients)
    .size(3.5, 3, unit="in")
    .survival("months", "died", by="arm", band=True, at_risk=True)
    .guide(axis="x", title="Months")
    .guide(legend="color", title="")
)
survival_curves.savefig("survival.svg")
```

![Two survival curves with censor marks, confidence bands and numbers at risk](../site/img/charts/survival.svg)

`band=True` adds the 95% confidence interval at each time (log-log scale; `ci` changes the
level), and `at_risk=True` the table under the axis, with one column for each x tick.
`ff.table(patients, ff.survival("months", "died", by="arm"))` gives the same estimates in percent.
finalfigure does not test the difference between arms: add a P value or hazard ratio from
your analysis with `ff.text()`.

## Dose-response curves

`.dose_response()` draws the readings and fits a four-parameter logistic curve to each group.
Hold an end of the curve where you know it, for example `bottom=0` for viability.

```python
from random import Random

import finalfigure as ff

rng = Random(2)
assay = [
    {"drug": drug, "dose": dose, "viability": 100 / (1 + (dose / middle) ** slope) + rng.gauss(0, 4)}
    for drug, middle, slope in (("Drug A", 0.05, 1.1), ("Drug B", 2.0, 1.5))
    for dose in (0.001, 0.01, 0.03, 0.1, 0.3, 1, 3, 10, 30, 100)
    for _ in range(3)
]
curves = (
    ff.Figure(assay)
    .dose_response("dose", "viability", by="drug", bottom=0)
    .guide(axis="x", title="Dose (µM)")
    .guide(axis="y", title="Viability (%)")
)
ic50 = ff.table(assay, ff.dose_response("dose", "viability", by="drug", bottom=0, output="ec50"))
curves.savefig("dose-response.svg")
```

![Measurements and fitted dose-response curves for two groups](../site/img/charts/dose-response.svg)

`ic50["ec50"]` holds the halfway dose of each drug, with its 95% interval in `ic50["low"]` and
`ic50["high"]`. You get an error in place of a number if that dose lies outside the ones you
tested, or if the readings jump between two doses. The figure still draws the best curve then, so
do not read a halfway dose off it.
`ff.table()` works the same way for `ff.summary()` and the other calculations, for numbers
you need in the text.

## Facets

```python
import finalfigure as ff

faceted = (
    ff.Figure(
        {
            "id": ["a", "b", "c", "d", "e", "f"],
            "x": [1.0, 2.0, 3.0, 2.0, 4.0, 5.0],
            "y": [2.0, 3.0, 4.0, 5.0, 6.0, 7.0],
            "panel": ["B", "A", "B", "C", "A", "C"],
            "group": ["g1", "g2", "g1", "g2", "g1", "g2"],
        }
    )
    .add(ff.point(), key="id", x="x", y="y", color="group")
    .facet("panel", cols=2)
)
faceted.savefig("facets.svg")
```

![Three panels with shared axes and group colors](../site/img/charts/facets.svg)

`.facet(...)` splits every layer by one column. Panels share their axis ranges and colors.
They are ordered by name, or as in a pandas categorical column, unless `order` lists every
panel once. Set `key` on the first layer that isn't `ff.text()`. Its column needs a different
value in every row. A line needs at least two points in each panel where it appears.
Bars, histograms, box plots and fits cannot be split. Put one figure for each group on a
[page](pages.md).

Each panel has a box and a tinted strip with its name. Change the tint with `strip_fill` and the
panel's background with `panel_fill`, or use `frame=False` for plain names without a box.

### Estimates in panels

Use one row for each observation and metric. This example names the rows itself, so a missing
observation leaves its row empty in that panel.

```python
import finalfigure as ff

rows, metrics = ["Site 1", "Site 2", "Site 3"], ["Recall", "Precision"]
values = [0.62, 0.71, 0.55, 0.80, 0.66]
data = {
    "id": ["r1", "r2", "r3", "p1", "p2"],
    "row": ["Site 1", "Site 2", "Site 3", "Site 1", "Site 2"],
    "metric": ["Recall"] * 3 + ["Precision"] * 2,
    "estimate": values,
    "lo": [value - 0.08 for value in values],
    "hi": [value + 0.08 for value in values],
}

panels = (
    ff.Figure(data, y="row", color="metric")
    .size(698, 358, unit="pt")
    .add(ff.segment(width=1.6), key="id", x="lo", x2="hi")
    .add(ff.point(r=2.8), x="estimate")
    .add(ff.text(format=".2f", align="left", fill="#1a1a1f"), text="estimate")
    .scale(x=ff.linear(domain=[0, 1], ticks=[0, 0.5, 1]), y=ff.band(rows))
    .guide(axis="x", title="Estimate (95% confidence interval)")
    .guide(axis="y", title="").guide(legend="none")
    .facet("metric", cols=len(metrics), order=metrics)
)
panels.savefig("estimates.svg")
```

![Recall and precision estimates with intervals and labels, leaving one row empty](../site/img/charts/estimates.svg)

A text layer without `x` gets its own column on the right of each panel. Add
`x="estimate"` to put the labels at the data instead. `format` takes number formats such as
`.2f` and `.0%`.

If two rows have the same name, use a numeric y column and set its ticks and tick labels.

## Other marks and transforms

To work with the numbers separately, pass the transform to `ff.table()`. Use
`ff.aggregate()` to combine rows by group or `ff.smooth()` for a rolling mean or a
locally fitted curve.

### Arcs

Each row draws a sector from `theta` to `theta2`. Angles run clockwise from 12 o’clock
in radians. Use the same center for all sectors to make a pie chart. Set the radius in points.

```python
from math import pi

import finalfigure as ff

parts = {
    "center": [0, 0, 0],
    "group": ["A", "B", "C"],
    "start": [0, pi, 1.5 * pi],
    "end": [pi, 1.5 * pi, 2 * pi],
}
plot = (
    ff.Figure(parts)
    .size(3, 3, unit="in")
    .add(
        ff.arc(radius=72), x="center", y="center",
        theta="start", theta2="end", color="group", key="group",
    )
    .guide(axis="none")
    .guide(grid="none")
)
plot.savefig("arc.svg")
```

![Three sectors with A covering half the circle and B and C each covering a quarter](../site/img/charts/arc.svg)

### Contour lines

Give `ff.contour()` a regular grid with one height at each pair of coordinates.
Choose the heights to trace with `levels`. Use `ff.table()` to get the coordinates
of the contour lines, then draw them with `ff.line()`.

```python
import finalfigure as ff

grid = [
    {"x": x, "y": y, "height": x**2 + y**2}
    for y in range(-3, 4)
    for x in range(-3, 4)
]
contours = ff.contour(x="x", y="y", z="height", levels=[2, 5, 8])
paths = ff.table(grid, contours)

plot = (
    ff.Figure(paths)
    .size(3.5, 3.5, unit="in")
    .add(
        ff.line(width=1.5),
        x="x", y="y", color="level",
        detail="path", order="order", key="contour_key",
    )
    .guide(legend="color", title="Height")
)
plot.savefig("contour.svg")
```

![Three nested contour lines for heights 2, 5 and 8](../site/img/charts/contour.svg)

Each row in `paths` is a vertex at (`x`, `y`). The `level` sets the color. Mapping
`detail="path"` keeps separate lines at the same height apart, and `order` connects the
vertices in sequence. Use `contour_key` to identify each vertex and `level_key` to identify
its height.

## Saving

To save an example in another format, change the file extension to `.pdf` or `.html`.
For `.png`, first install the [PNG extra](export.md#png).

`plot.savefig(...)` writes a file. `plot.to_svg()`, `plot.to_pdf()`, `plot.to_png()` and
`plot.to_html()` return the same content. `plot.save_spec("figures")` saves the figure
itself for the command line and the editor. If you have edited the figure in the browser,
`save_spec` raises an error to protect those edits. Using `overwrite=True` discards them.
Use `ff.Figure.load("figures/results/spec.json")` to reopen a figure with the ID `results`.
