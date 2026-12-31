# Changing an existing figure

If the figure's folder has a `spec.script.json`, or the file that `annotation_overrides` or
`overrides` names in its `spec.json`, start with
[Figures that were adjusted by hand](#figures-that-were-adjusted-by-hand).

1. **Keep the old version.** Copy the SVG you were given to `old/figure-1.svg` first, because the
   script writes over it. Then run the script unchanged. If its SVG differs from the copy, say so
   before changing anything.
2. **Make only the changes asked for.** Leave the rest of the script alone. List anything else
   that looks wrong in your report.
3. **Draw it again** and put the new SVG in `new/figure-1.svg`, under the same name.
4. **Compare them:** `finalfigure compare old new` opens a local page with the two side by side
   and boxes around what differs. It runs until stopped. Give the person the link it prints if you
   can leave it running, and the command if you cannot.
5. **Look at both drawings yourself.** Every difference should come from a change on the list or
   follow from one. Hiding a legend, for example, makes the plot wider, which moves every mark and
   puts one box over the whole plot. Report both kinds.

To replace a legend with names on the lines, use `.guide(legend="none")` and one `ff.text` in each
line's color at its last point, as in [figure.md](figure.md). If the script sets no colors, give each
group its present one with `ff.categorical(levels=[...], range=[...])`, and use the same list for the
names. The default colors are in [SKILL.md](../SKILL.md). `ff.direct_labels` is for scattered
points: it finds free space around each one.

## Figures that were adjusted by hand

A person can move labels and panels in the browser with `finalfigure review`. Those changes are in
`figures/<id>/spec.json`, not in the script. A file beside it called `spec.script.json` means there
are some, and `save_spec` then stops with "has changes saved in the browser editor". A person who
moved only labels leaves no such file, just the file of label positions.

Keep the person's changes, and put them in the script:

1. Copy the whole figure folder to `old/`.
2. Compare the two JSON files to see what was changed: often the order of the panels, a size or a gap.
   Moved labels are not in them. They are in the file that `annotation_overrides` names, in the same
   folder as `spec.json`. Leave it there: a script that calls `save_spec` before `savefig` finds it.
   The folder is named after the figure's `id`. If you change the `id`, rename the folder too, or the
   moved labels are lost.
3. Make the same changes in the script, and check that nothing was missed:
   `page.to_json() == ff.PageBuilder.load("figures/figure-2/spec.json").to_json()`. Use
   `ff.FigureBuilder` for a single figure. This does not cover moved labels, so also draw the
   figure and see that they are where the person put them.
4. Make the change you were asked for, and save with `save_spec("figures", overwrite=True)`.
5. Tell the person which changes made by hand you kept. If panels moved, their letters changed too,
   so the figure's legend and the text need checking.

Until step 3 is true, `overwrite=True` throws away the person's work. Discard it only when they have
asked for that.

## Labels a person can move

To let someone move the labels of a scatter plot, give the points a `key`, the labels an ID and a
file for their positions:

```python
import finalfigure as ff

data = {"name": ["A", "B", "C"], "x": [1, 2, 3], "y": [0.3, 0.7, 0.5]}
plot = (
    ff.Figure(data, id="samples")
    .add(ff.point(), key="name", x="x", y="y")
    .annotate(ff.direct_labels(id="names", text="name"))
    .annotation_overrides("labels.json")
)
plot.save_spec("figures")
plot.savefig("samples.svg")  # after save_spec, which is how it finds the saved positions
```

They then run `finalfigure review figures/samples/spec.json` and drag.
