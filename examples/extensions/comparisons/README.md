# finalfigure-comparisons

This example package adds paired dots and group intervals to finalfigure.
Run `uv pip install .` from this directory in a fresh Python 3.12 or 3.13
environment. This installs the recipes and finalfigure 0.1.1.

A colleague with the same version of finalfigure can open the saved drawing,
move a label, resize it and export it without the extension.

## Paired dots

```python paired
import finalfigure as ff
from finalfigure_comparisons import paired

data = {
    "model": ["Atlas", "Birch", "Cobalt", "Delta", "Ember"],
    "before": [15, 26, 33, 21, 48],
    "after": [42, 47, 23, 38, 56],
    "tag": ["", "", "C", "", ""],
}
plot = paired(
    ff.Figure(data, id="changes"),
    row="model", before="before", after="after", label="tag",
)
plot = (
    plot.scale(y=ff.band(data["model"]))
    .guide(axis="x", title="Score")
    .guide(axis="y", title="")
    .size(3.25, 2.3)
    .annotation_overrides("positions.json")
)
plot.save("figures")
plot.savefig("changes.pdf")
```

Blue dots show the first measurement, orange dots the second. Each row needs
a unique, stable key. Use sample codes that are safe to include in the output.
Only nonblank labels appear. Set `label_at="before"` to label the first dot.

Run `finalfigure review figures/changes/spec.json` to move a label. Share the
whole `figures/changes` folder, including `positions.json` after an edit.
Keep the Python script and the extension to regenerate the plot from new data.

The standalone editor's size controls are unavailable for these two
recipes. Use the page editor to resize panels together, or resize a saved plot
in Python with just finalfigure installed.

```python reader
import finalfigure as ff

saved = ff.Figure.load("figures/changes/spec.json")
saved.size(5.75, 2.3).savefig("wide.pdf")
```

## Group intervals

```python intervals
import finalfigure as ff
from finalfigure_comparisons import intervals

data = {"set": ["A"] * 4 + ["B"] * 4, "value": [2, 3, 5, 4, 4, 5, 7, 6]}
plot = intervals(ff.Figure(data, id="groups"), by="set", value="value")
plot = plot.size(3.25, 2.3)
plot.save("figures")
plot.savefig("groups.svg")
```

The point and error bar both use finalfigure's built-in mean and standard
deviation calculation. Start both recipes with a figure without default
channel mappings. Default mappings apply to every layer, including summary
rows that may lack the original fields.

## Saved edits

The paired recipe locates the selected endpoint as it adds the point layer.
Its annotation ID identifies the endpoint and the row, measurement and label
column names. The ID stays constant if layer order or row order changes.
The figure's position file stores each offset under that ID and the row key.

If a row disappears or the label moves to another endpoint or column, the
editor marks the old edit **stale** under **Saved adjustments**. Exports
skip stale edits without warning. For example, renaming `tag` to `note` and
rebuilding with `label="note"` returns C to automatic placement. Check for
stale edits before exporting. Keep the same `positions.json` file so restoring
the original target restores the edit.

If a key or column changes meaning while keeping its name, start a new figure
folder. The recipe cannot infer that change. This version permits one
directly labeled layer per figure.

## Local compatibility check

Run the [two check commands](https://github.com/davidwumdphd/finalfigure/blob/main/CONTRIBUTING.md#extension-checks)
from this directory.

The reader first opens the edited figure in `fixtures/paired-0.1.0a1/`, saved
with finalfigure-comparisons 0.1.0a1 and finalfigure 0.1.0. It then applies a
copy of that original `positions.json` to the newly built figure. Both must
keep Cobalt's label on the after point with the same offset. Keep these two
reference files unchanged when updating the recipe.

Separately, the check compares the author's exports to the reader's, makes a
new edit, checks four variations built with the same recipe version and
resizes both panels through the page editor's review service.
Only the check uses the version-specific review service. The recipes use the
top-level Python interface and produce normal version 2 files.

To open the result in the page editor, run this from the same directory.

```console
uv run --isolated --no-project --with "finalfigure==0.1.1" finalfigure review plots/review/page/spec.json
```
