# finalfigure-forest

A forest plot recipe for finalfigure. It draws one row per category with a
point estimate, a low and high bound, and an optional vertical reference line.
You supply all the numbers. The package does no statistical calculations.

Run `uv pip install .` from this directory in a fresh Python 3.12 or 3.13
environment. This installs the recipe and finalfigure 0.1.0.

## Example

Save this as `example.py` outside the source tree and run `python example.py`.
The data are synthetic.

```python forest
import finalfigure as ff
from finalfigure_forest import forest

data = {
    "program": [
        "Group format",
        "Home practice",
        "Peer support",
        "Short sessions",
        "Weekly reminder",
        "Written guide",
    ],
    "difference": [0.3, 3.1, 2.2, -2.1, 1.0, -0.9],
    "lower": [-1.5, 1.6, 0.9, -3.6, -0.4, -2.0],
    "upper": [1.6, 5.0, 3.4, -1.0, 2.1, 0.6],
}

plot = (
    forest(
        ff.Figure(data, id="programs"),
        category="program",
        estimate="difference",
        low="lower",
        high="upper",
        order=[
            "Home practice",
            "Peer support",
            "Weekly reminder",
            "Group format",
            "Written guide",
            "Short sessions",
        ],
        reference=0,
    )
    .scale(x=ff.linear(domain=[-4, 6], ticks=[-4, -2, 0, 2, 4, 6]))
    .guide(axis="x", title="Difference in score (points)")
    .guide(axis="y", title="")
    .size(4.5, 2.75)
)

plot.save("figures")
plot.savefig("programs.svg")
```

This saves the editable figure in `figures/programs` and a vector copy in
`programs.svg`.

## Options

- `category`, `estimate`, `low` and `high` are the names of your columns.
- `order` lists the category names from top to bottom. To keep the order of your
  data, pass the category column itself, such as `order=data["program"]`.
- `reference` is the position of the vertical line. The default is `0`. Pass
  another number to move it or `None` to leave it out.

`forest` returns a finalfigure builder, so you can set axes, titles and size or
add layers afterwards, as in the example.

## Share with a colleague

Send the entire `figures/programs` folder. Your colleague needs only the
same version of finalfigure. From the folder that contains `figures`, they
can export a copy measuring 6 by 3 inches.

```python reader
import finalfigure as ff

saved = ff.Figure.load("figures/programs/spec.json")
wide = saved.size(6, 3)
ff.check(wide.resolve(), overlaps=True, trimmed=True)
wide.savefig("programs-wide.svg")
wide.savefig("programs-wide.pdf")
```

To rebuild the plot from new data, use this package and the original script.

## Assumptions and limits

- Each category is a unique string and has exactly one row.
- `order` includes every category once.
- Estimates and bounds are numbers on the same scale, with none missing. Each
  low bound is no greater than its estimate, and each high bound is no less.
- The package does not check these conditions, so check your data first.
- Bounds can be asymmetric. Say in your caption what they represent, such as a
  95% confidence interval.
- When you set the x axis, include all bounds and the reference value in its
  domain.
- Start with `ff.Figure(data, id=...)` without default mappings.
- There are no pooled summaries, subgroup headings, weighted markers or columns
  of printed estimates.

The [compatibility check](https://github.com/davidwumdphd/finalfigure/blob/main/CONTRIBUTING.md#extension-checks)
verifies the estimates, bounds and reference line at two print widths.
