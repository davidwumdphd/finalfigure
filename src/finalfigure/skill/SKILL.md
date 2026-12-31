---
name: finalfigure
description: Use when making, revising or restyling a scientific figure in Python with finalfigure, assembling panels into a multi-panel figure at a journal's printed size, matching a journal or lab figure style, or when a script imports finalfigure or raises a finalfigure ResolveError.
---

# finalfigure

finalfigure turns data into publication figures at their exact printed size. A figure is a
short Python script. Anything it cannot draw correctly raises an error that says what to fix.

## Guides

Read the one for the job before writing code. Each has complete examples to adapt.

| Job | Guide |
|---|---|
| Make a figure from data | [guides/figure.md](guides/figure.md) |
| Put panels on a page | [guides/page.md](guides/page.md) |
| Change an existing figure | [guides/revise.md](guides/revise.md) |
| Match a journal's or lab's style | [guides/style.md](guides/style.md) |

A new multi-panel figure in a lab style needs three: figure, page and style. For a chart
these do not cover, see <https://github.com/davidwumdphd/finalfigure/blob/main/docs/charts.md>
or the docstrings in the installed `finalfigure/spec/builder.py` and `nodes.py`.

## Steps

1. **Read the data.** Note the columns, units, groups, repeats and gaps.
2. **Write a script** that reads the file and sets the final printed size, as in
   `.size(89, 65, unit="mm")`. Turn on `.checks(overlaps=True, trimmed=True)`.
3. **Draw it.** Save the PDF and SVG, and a PNG to look at: `plot.savefig("check.png", dpi=200)`.
   PNG needs `pip install "finalfigure[png]"`.
4. **Open the PNG and look.** Its background is transparent, so put white behind it if your viewer
   shows it on black. Go through the list below, fix the script and look again.
5. **Report** the files, their size, and what each mark shows. End with the choices you made
   that the request did not settle.

Plot what was measured and what was asked for. Fitted curves, trend lines, statistical tests
and significance marks go in only when the request names them. When one would help, offer it in
the report. When readings are repeated, show each reading with a line or bar at the mean.

## What to look for

- Lines carry their names at their ends, in the line's color. A legend is for groups that
  cannot be labeled.
- Axis titles are in plain words with units: "Dose (µM)", not "dose_um".
- Axes start and end where the data make sense: no negative weeks or doses. Set a range with
  `.scale(...)` when the automatic one is not right.
- One group has one color in every panel.
- Boxes, bars and points are light enough to see the data behind them.
- Text, marks and panel letters are clear of each other, and no large area is empty.

## Rules that save time

- A figure has one table, and every layer reads it. Columns cannot have gaps. To leave a row
  out of a layer, leave its `color` column blank and use `ff.categorical(..., blank="skip")`.
- A column of dates gets a date axis. `ff.log()` makes either axis a log axis. Both choose their
  own range and ticks unless you set them.
- `ff.summary` turns raw readings into means with error bars, `.survival` and `.dose_response` fit
  curves, `.sina(...)` shows every value in each group, and `ff.point(spread=True)` separates
  overlapping dots along the categorical axis. For numbers or dates on both axes,
  `spread="x"` keeps y exact and `spread="y"` keeps x exact. Omit `spread` to keep both exact.
  `ff.table(data, transform)` returns the numbers they draw.
- `ff.val(...)` places a label, a reference line or a bracket at a fixed position, in the units of
  the axis. Every other mark takes its positions from columns, which plain strings name.
- Groups take these colors in the order of the legend, which is alphabetical unless the column is
  numbers or a pandas category, which keeps its own order: `#3969AC`, `#E68310`, `#11A579`, `#7F3C8D`,
  `#BE123C`, `#008695`. Pass others with `ff.categorical(..., range=[...])`.
- Text is 7 points and axis titles are 8, at the printed size.
- `.checks(...)` raises an error that lists text on top of text and marks cut off at the plot's
  edge. It does not notice points that hide each other.
- A legend goes in a row above the plot, or at the right when it does not fit or the plot has a
  `.frame(...)`. Choose with `.guide(legend="color", orient="top")` or `orient="right"`.
- Dots have a thin dark outline; `ff.point(stroke_width=0)` removes it. For hundreds of dots that
  overlap, use `ff.point(r=1.5)`, which has none.
- `.guide(grid="x")` keeps the horizontal gridlines only, and `.guide(grid="none")` removes both.
- `dx`, `dy`, line widths and radii are in points (72 to the inch). Positive `dy` moves down.
- A bar layer with a `color` column draws grouped bars; `ff.bar(stack=True)` stacks them.
- Panels that span rows and legends shared by panels are not supported.

## Errors

| Message | Fix |
|---|---|
| `top-grid ... legends need a frame` | Label the lines and hide the legend, or use `orient="top"` or `orient="right"` |
| `figure ink extends outside the physical page (right=62pt)` | Make that margin larger by the amount shown, or hide a legend you no longer need |
| `... is outside the declared y range` | Widen the range in `.scale(...)`; it is never widened for you |
| `page content needs 421pt of height` | Add the shortfall to the page height |
| `style settings need a plot whose script sets .frame(...)` | Pass a theme when saving, as in the style guide |
| `... has changes saved in the browser editor` | A person moved something by hand. Read the revise guide before saving |
