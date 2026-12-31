# Moving labels by hand

Drag a label in the browser and save its position with the figure.

## Set up a figure

Give the labels an ID, give the points a `key`, and name one file to hold saved positions:

```python
import finalfigure as ff

data = {"label": ["A", "B", "C", "D"], "x": [1, 2, 3, 4], "y": [0.3, 0.7, 0.5, 0.9]}
plot = (
    ff.Figure(data, id="my-plot")
    .add(ff.point(), key="label", x="x", y="y")
    .annotate(ff.direct_labels(id="model-labels", text="label"))
    .annotation_overrides("overrides/annotations.json")
)
plot.save_spec("figures")  # writes figures/my-plot/spec.json
```

Then open the saved figure and drag a label:

```console
finalfigure review figures/my-plot/spec.json
```

The new position is saved in `figures/my-plot/overrides/annotations.json`. The next time the
script runs, it uses the position too, as long as `save_spec` comes first:

```python
plot.savefig("my-plot.pdf")
```

The positions stay beside `spec.json`, even if you name another folder for images and fonts with
`--root` or `root=`. The folder has the name of the figure's `id`, so if you change the `id`, rename
the folder too.

When you load a figure and add it to a page, the page starts with the figure's saved label
positions. If the first save asks you to copy the positions file, copy it to the path shown
and save again. After that, moving a label on the page leaves the original figure alone, and
vice versa. `ff.compose()` uses the positions saved with each figure.

A position is stored as a distance from its point, under the point's `key`. It follows the
label when rows are reordered, the data change or the figure is resized. Reset in the editor
returns a label to its automatic place. If a saved position puts a label off the page, the
editor still opens, so that you can reset it.

`key` values are written, unseen, in SVG and HTML files and in the saved figure. So are the
names in a `color` or `detail` column, even without a legend. Use sample codes, never a
patient's name or record number.

## Labels on one layer of several

Labels go on the first layer unless you name another. Layers are counted from 0:

```python
line_and_points = (
    ff.Figure(data, id="line-and-points")
    .add(ff.line(), x="x", y="y")
    .add(ff.point(), key="label", x="x", y="y")
    .annotate(ff.direct_labels(id="model-labels", text="label", from_layer=1))
    .annotation_overrides("overrides/annotations.json")
)
```

The layer must be points. A blank label is left out. Labels keep clear of points where there is
room, but not of lines, so move those that touch one. A figure can label one layer, and not one that uses
facets or a fitted, binned or summarized layer.

## Notes you can drag

Give a text layer an ID to move it in the same way:

```python
with_note = (
    plot.frame(left=50, right=80, top=30, bottom=50)
    .add(ff.text(id="group-label", content="Group A"), x=ff.val(2), y=ff.val(0.8))
)
```

This needs a frame, one fixed position and unrotated text. The saved distance replaces the
text's `dx` and `dy`.

The editor changes positions, not wording. It opens pages as well as single figures, and only
this computer can reach it.
