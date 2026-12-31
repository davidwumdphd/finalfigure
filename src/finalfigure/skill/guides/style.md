# Matching a style

Put the style in one file that every figure script imports. It holds a theme (text sizes and line
widths), a profile (one color for each group) and a `save` function that checks each figure.

```python
"""lab_style.py: the lab's figure style."""

from dataclasses import replace

import finalfigure as ff
from finalfigure.theme import hex_rgb, theme_house

COLUMN_MM = 85
MARGINS = {"left": 38, "right": 46, "top": 8, "bottom": 32}  # points; names or a legend go on the right
LINE_PT = 1.25
COLORS = {"Vehicle": "#7A7A7A", "Drug": "#1F6FB2", "Combo": "#C8442B"}

THEME = replace(
    theme_house(),
    title_size_pt=7.0,  # axis titles
    label_size_pt=6.0,  # tick labels
    legend_text_size_pt=6.0,
    axis_width_pt=0.5,
    swatch_pt=5.0,
    ink=hex_rgb("#000000"),  # text
    axis_gray=hex_rgb("#000000"),  # axis lines
)
PROFILE = ff.StyleProfile(
    theme="house",
    factors={"treatment": ff.FactorStyle(list(COLORS), colors=list(COLORS.values()), title="")},
)


def save(plot, name, type_sizes=(6, 7)):
    plot = plot.checks(type_sizes=type_sizes, overlaps=True, trimmed=True)
    for ending in ("pdf", "svg"):
        plot.savefig(f"{name}.{ending}", theme=THEME)
    plot.savefig(f"{name}-check.png", dpi=200, theme=THEME)  # to look at, not to send
```

A figure script starts with `import finalfigure as ff` and
`from lab_style import COLORS, COLUMN_MM, LINE_PT, MARGINS, PROFILE, save`, then sets only what is
its own:

```python
rows = [
    {"treatment": name, "day": day, "cells": 20 * growth**day}
    for name, growth in (("Vehicle", 1.5), ("Drug", 1.3), ("Combo", 1.1))
    for day in range(8)
]
growth = (
    ff.Figure(rows, id="growth")
    .size(COLUMN_MM, 60, unit="mm")
    .frame(**MARGINS)
    .add(ff.line(width=LINE_PT), x="day", y="cells", color="treatment")
    .scale(x=ff.linear(domain=[0, 7], ticks=list(range(8))))
    .guide(grid="none")
    .guide(axis="x", title="Day")
    .guide(axis="y", title="Cells (thousands)")
    .guide(legend="none")
    .profile(PROFILE)  # after the layers
)
for name, fill in COLORS.items():
    end = next(row["cells"] for row in rows if row["treatment"] == name and row["day"] == 7)
    growth = growth.add(
        ff.text(content=name, dx=5, align="left", fill=fill, weight=600), x=ff.val(7), y=ff.val(end)
    )
save(growth, "growth")
```

- **Where the theme goes:** `theme=` on `resolve` and `savefig`, for figures and pages alike. A
  figure saved for the browser with `save_spec` keeps the theme it names, not this one, so its text
  sizes differ there.
- **Margins:** the same `.frame(...)` in every single figure gives them all the same plot area.
  Without it, each figure's margins follow its own labels. Leave it out for panels on a page, which
  are lined up for you, and for a figure split with `.facet(...)`.
- **Colors:** the profile colors a column called `treatment`. A group it does not know raises an
  error. A column with another name is not colored by it, so rename the column. The profile does not accept
  blank names. For a layer that skips rows, leave the profile out and use
  `ff.categorical("treatment", levels=list(COLORS), range=list(COLORS.values()), blank="skip")`.
- **Pages:** panel letters are set by `ff.page(size="letter", labels="a", label_size=9)`. Add their size to
  `type_sizes`.
- **Fonts:** Inter is built in. For another font, add
  `.font("Regular.ttf", "SemiBold.ttf", "Bold.ttf")` to every figure or page, with a file for each
  weight the figures use.
- **Rules that are not settings,** such as the ending of a file name, go in `save` too.

For a color scale that runs from low to high, use `ff.sequential(...)`. `.theme("publication")`,
`"house"`, `"presentation"`, `"monochrome"` and `"editorial"` are ready-made looks.

For Nature or Science, `.theme("nature")` or `.theme("science")` sets the text sizes and, on a page,
the panel letters. The `"science"` sizes come from the author guide of Science Advances. `"nature-one-column"`, `"nature-two-column"` and the same for `science` are widths
that `.size(...)`, `ff.page(size=(..., height))` and `widths=` accept. To format figure and panel labels, run
`finalfigure assemble DIR --captions FILE --journal science --save-captions NEW`.
Use a numbered heading like `## Figure 2`, a title like `**Fig. | Measurements.**` and one
`### Panel` line per panel, in drawing order. The command leaves cross-references in prose
untouched. Check them against the new labels.

`.theme("nejm")` gives the look of a New England Journal of Medicine figure: on a page, capital letters, a
frame and lines between panels. It sets no widths and does not rename captions. For any other journal, ask for its
figure guide and write a style file as above.
