# Figure style

The look every new figure gets from the `house` theme. Sizes are at final print
size: 1 pt in the figure is 1 pt on the page.

## Text

| Element | Size (pt) | Weight |
|---|---:|---|
| Panel letter | 10 on a page, 14 on a plate | Bold, outside the plot |
| Axis title | 8 | Regular |
| Tick and category labels | 7 | Regular |
| Legend | 7 | Regular |
| Value labels and notes | 6 | Semibold for values, regular for notes |

- Inter throughout.
- Rotate the y-axis title. Put `%` on every tick of a percent axis.
- Facet panels have a thin slate box and a pale strip with the name in semibold. Axis titles
  appear once for the whole grid. `.facet(..., frame=False)` draws plain names instead.
- Label lines directly, in the color of the line, instead of using a legend.
- A legend is one row centered above the plot, without a title. If the names do not fit in one row, or
  the plot has a set `.frame(...)`, they go in a list at the right. To choose, add
  `.guide(legend="color", orient="right")` or `orient="top"`. Add `title="Arm"` for a title.

The theme sets every row except panel letters, value labels and notes. Pass
`size=6` to `ff.text` for those.

## Lines and points

| Element | Width (pt) | Color |
|---|---:|---|
| Axis lines and ticks | 0.75 | `#333333` |
| Gridlines | 0.375 | `#E2E8F0` |
| Dot outline | 0.5 | `#0F172A` |

- Show the left and bottom axis lines only.
- Use horizontal gridlines only: add `.guide(grid="x")`. Automatic figures draw
  both directions without it. Only the `nejm` theme draws none.
- Dots and color bars have a thin dark outline. Dots with a radius under 2 points have none,
  because it would hide their color. `ff.point(stroke_width=0)` removes the outline from dots,
  and `.theme("house_dots")` makes it as heavy as the one on bars.
- For hundreds of dots that overlap, use smaller ones: `ff.point(r=1.5)`.

## Colors

Categories take these colors in order: blue `#3969AC`, orange `#E68310`, green
`#11A579`, purple `#7F3C8D`, crimson `#BE123C`, teal `#008695`, pink `#E73F74`,
indigo `#4B4B8F`, slate `#64748B`. More than nine categories raise an error;
supply a larger palette. Text is `#0F172A`.

Give a category that recurs across figures one fixed color with a
`StyleProfile`. A project with its own color meanings keeps them in its own style
guide and links here.

## Changing the style

Edit `theme_house` in `src/finalfigure/theme.py` and this page together. Saved
figures that name `house` follow the change; figures that name another theme do
not.
