# Writing a Python extension

Start with a Python function in your script or notebook. It adds layers to
a figure and returns the result. Packaging is optional. It lets colleagues
import the function to plot their own data.

## A dot plot

With finalfigure installed, define a function that draws one dot per category.
Each category must identify one row.

```python function
import finalfigure as ff


def dots(plot: ff.FigureBuilder, *, category: str, value: str) -> ff.FigureBuilder:
    return plot.add(ff.point(fill="#265fa6"), key=category, x=value, y=category)
```

`plot.add()` returns a new figure builder. Return it so the caller can set
the order, titles and size. Run this next in the same script or notebook
to put B first and save a figure measuring 3.25 by 2 inches.

```python draw
data = {"name": ["A", "B", "C"], "score": [2, 4, 3]}
plot = (
    dots(ff.Figure(data, id="scores"), category="name", value="score")
    .scale(y=ff.band(["B", "A", "C"]))
    .guide(axis="x", title="Score")
    .guide(axis="y", title="")
    .size(3.25, 2)
)
plot.save("figures")
plot.savefig("scores.svg")
```

## Sharing a saved figure

Only the author needs `dots`. Send the whole `figures/scores` folder,
including any resources and saved label positions. A colleague with the
same version of finalfigure can run this from the parent of `figures`.

```python reader
import finalfigure as ff

saved = ff.Figure.load("figures/scores/spec.json")
saved.savefig("copy.svg")
wide = saved.size(5.75, 2)
ff.check(wide.resolve(), overlaps=True, trimmed=True)
wide.savefig("wide.pdf")
```

With these options, `ff.check` raises an error if text overlaps other text or
if marks are cut off. Marks can overlap each other.

## Example packages

- [Forest plots](https://github.com/davidwumdphd/finalfigure/tree/main/examples/extensions/forest)
  draw estimates and intervals you supply, with an optional reference line.
- [Comparisons](https://github.com/davidwumdphd/finalfigure/tree/main/examples/extensions/comparisons)
  connect paired measurements or summarize a group. The paired plot also
  keeps manual label adjustments when rows change order.

To try both, activate a fresh Python 3.12 or 3.13 environment. From the root
of the [source repository](https://github.com/davidwumdphd/finalfigure),
install the example folders with [uv](https://docs.astral.sh/uv/). Then run
the Python examples in either README.

```console
uv pip install ./examples/extensions/forest ./examples/extensions/comparisons
```

## Packaging

If others want to import `dots`, create a package directory. Copy the import
and function from [A dot plot](#a-dot-plot) into
`src/finalfigure_dots/__init__.py`. Beside `src/`, create `pyproject.toml`.

```toml project
[project]
name = "finalfigure-dots"
version = "0.1.0a1"
requires-python = ">=3.12"
dependencies = ["finalfigure==0.1.0"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
```

From the directory containing `pyproject.toml`, build the wheel and install
it in an active virtual environment. Share the wheel in `dist/` with other
authors.

```console
uv build --wheel
uv pip install dist/finalfigure_dots-0.1.0a1-py3-none-any.whl
```

In a new script, replace the function definition with these imports, then
run the same plotting code starting at `data =`.

```python imports
import finalfigure as ff
from finalfigure_dots import dots
```

## Layers

Use the top-level `finalfigure` interface. Pass a dictionary of columns, a list
of row dictionaries or a pandas DataFrame. Drop or fill missing values in
the columns you plot. Start with `ff.Figure(data, id=...)` without default
mappings. A mapping such as `color="group"` on the figure
applies to every layer, including summaries that might lack that column.

- `plot.add(mark, key="id", x="time", y="score")` maps column names to a
  mark. Choose a key column with a unique, stable value per row. Layers
  can reuse the same key column. All layers share the figure's data.
  Add layers in drawing order, background first.
- `ff.point(r=3, fill="#265fa6")` draws a point per row. Radii, line widths
  and cap lengths are in points.
- `ff.segment(width=1.5, ink="#64748b", cap=5)` connects two values per row.
  Map `x`, `x2` and `y` for horizontal segments or `x`, `y` and `y2` for vertical
  segments. Omit `cap` for plain ends.
- `plot.add(ff.rule(color="#64748b", dash=(4, 2)), y=ff.val(3.5))` draws a
  horizontal line at a constant. Use `x` instead for a vertical line.
- `ff.band(levels)` sets category order, top to bottom on the y axis. Include
  every category once, as a string. Use this for codes like `"01"` and `"1"`
  that would otherwise be read as the same number.

By default the numeric axis covers all layers, including both ends of a
segment and any reference line. For a fixed range, use a scale such as
`.scale(x=ff.linear(domain=[0, 5], ticks=[0, 1, 2, 3, 4, 5]))`. Include every
value you want to show. Setting the x scale preserves any existing y scale.
See [Charts](charts.md) for more on automatic scales and ordering.

If you need a new calculation, prepare the columns before constructing the
figure or use a built-in transform. Saved figures contain the results of your
Python calculations. Opening one never runs your extension. Keep custom classes,
callbacks and private finalfigure imports out of the recipe.

For movable labels, give each annotation a stable ID and each point a stable
key. A layer index can select the current target but makes a poor ID because
it changes when layers move. Version 0.1.0 permits one directly labeled layer
per figure. See [Moving labels by hand](annotations.md).

## Compatibility

These examples target finalfigure 0.1.0. The supported approach uses the
documented Python functions to build a standard figure. Custom renderers,
new mark classes and code that runs when a figure opens are outside this
interface. Keep the exact version pin until you test another version.

Before widening the pin, try the same handoff with each version you plan
to support. Open a previously saved figure and a freshly built one without
your package. Check the resized plots against the input values. On the same
system with matching dependencies, `copy.svg` and `scores.svg` should match
byte for byte. Different font library versions can change the embedded fonts.

For movable labels, rebuild with reordered rows and verify that a saved
adjustment follows the same item. If you rename the target, check **Saved
adjustments** in the editor. Exports skip stale adjustments without warning.
