# Pages and multi-panel figures

Put several plots on one page at an exact printed size.

## A page

`ff.page()` lays out figures in rows on a page of fixed size. It adds the panel letters
and lines up the plot areas:

```python
import finalfigure as ff

figure_a, figure_b, figure_c = (
    ff.Figure({"x": [1, 2, 3], "y": [2, 4, height]}, id=name).add(ff.line(), x="x", y="y")
    for name, height in [("first", 5), ("second", 3), ("third", 8)]
)

page = (
    ff.page(
        id="analysis-page",
        size="letter",
        margins=0.75,
        unit="in",
        labels="A",
        label_size=10.0,
        label_weight=700,
    )
    .row(
        [figure_a, figure_b],
        widths=["half-width", "half-width"],
        height=3.0,
        gap=0.5,
        unit="in",
    )
)

page.save_spec("figures")
page.savefig("analysis-page.pdf")
```

`save_spec` raises an error if the saved page was changed in the browser since the script
last wrote it. Call it before `savefig`, so that the script stops before it draws over a PDF
of the changed page. Pass `overwrite=True` to discard those changes. To keep them, make the same
changes in the script, then save once with `overwrite=True`. Or start the script from
`ff.PageBuilder.load("figures/analysis-page/spec.json")` from now on. A loaded page keeps the data it
was saved with. Labels moved in the browser do not stop the script: they stay where you put
them, as long as `save_spec` comes before `savefig`. Each figure on a page needs its own file for
them, named with `.annotation_overrides(...)`. A loaded page looks for its images, fonts and data files
beside `spec.json`. If they are somewhere else, name that folder: `page.savefig("page.pdf", root=".")`.

Presets use the 6.5 by 9 inch content area of a Letter page with 1 inch margins:

| Fraction | Width preset | Width (in) | Height preset | Height (in) |
| --- | --- | ---: | --- | ---: |
| Full | `full-width` | 6.5 | `full-height` | 9 |
| Half | `half-width` | 3.25 | `half-height` | 4.5 |
| Two thirds | `two-thirds-width` | 4.33 | `two-thirds-height` | 6 |
| One third | `third-width` | 2.17 | `third-height` | 3 |

Use these names in `widths` and `height`, or set `figure = figure.size("half-width", "third-height")`.
Gaps and panel letters need room of their own: two half-width panels fill 6.5 inches, so the
page above has 0.75 inch margins to make room for its gap.

Every plot is drawn at its final size, so text and lines stay the same in each panel. All
panels use the page's theme and font. Set [custom fonts](styling.md#custom-fonts) with
`page = page.font(...)`, even if the plots already specify a font.

Plots in a row are lined up by their plot areas. A plot
with its own `.frame(...)` keeps it, so the others in its row must be able to match it. Faceted
figures keep their own layout. A row or page that does not fit raises an error.

To write a title after each panel letter, add `titles=["Survival", "Symptom score"]` to `.row(...)`.
The page needs `labels=` for this.

Panels cannot span rows or share a legend yet.

## Images

`ff.image()` makes a panel from a PNG or JPEG file, such as a micrograph, a blot or a drawing.
To run this example, use `import finalfigure as ff` and put `cells.png` and `blot.png`
in the current folder or change the paths to your own images.

```python
cells = ff.image(
    "cells.png", id="cells", width=3, label="GFP", pixel_size=0.65, scale_bar=50,
)
blot = (
    ff.image("blot.png", id="blot", width=3, margins=(36, 0, 14, 0))
    .add(ff.text(content="Vehicle", dy=-5), x=ff.val(100), y=ff.val(0))
    .add(ff.text(content="Drug", dy=-5), x=ff.val(300), y=ff.val(0))
    .add(ff.text(content="50 kDa", dx=-4, align="right"), x=ff.val(0), y=ff.val(150))
)
images = ff.page(size=(6.5, 3), labels="a").row([cells, blot], widths=[3, 3], height=2.4, gap=0.5)
```

The image is shown whole and never stretched, cropped or sampled again. If its panel has other
proportions, it is as large as fits, from the top left. Crop it before you add it, because a
cropped picture would still carry its hidden part.

`pixel_size` is what one pixel shows, in micrometers unless you set `scale_unit`, and
`scale_bar` is the length of the bar in the same unit. The label and bar are white; `ink`
changes that. `margins` leave room for text around the image, in points at the left, right, top
and bottom. Text and marks you add are placed by pixel, counted from the top left corner. Pass a
table as the second argument to place marks from its columns.

Notes stored in the file, such as a patient's name, a date or a place, are left out of the
figure. Names written in the picture itself are not, so check for those. A saved figure points
to the image file and stops if the file has changed. To open one whose image is in the folder you
work in, add `--root .` to `finalfigure render` or `finalfigure review`. Save TIFF files as PNG first. Colors are
read as sRGB.

## Changing a page in the browser

First run [A page](#a-page) to save the page specification. Then open it in the editor.

```console
finalfigure review figures/analysis-page/spec.json
```

**Page layout** sets one to three equal columns, the paper size, margins, gaps, panel height,
letters and panel order. A change to the columns, margins, column gap, panel height or page
width gives every panel the same size. Labels with saved positions can be [dragged](annotations.md). A change
is drawn and saved at once. One that does not fit is refused, and the last good page stays. The
**PDF** and **SVG** buttons download the page as saved.

**Style** sets text sizes, line widths and point size for the whole page or for one panel, and
axis titles, ranges and ticks for one panel. It works on plots of points, lines and text whose
script sets the frame and gives both axes a range, ticks and tick labels. In code,
`page = page.style(label_size_pt=8, axis_width_pt=0.75)` does the same, with the same limits. A single
figure opened in the editor has these controls too, along with its size.

### Adding and removing panels

Run [A page](#a-page) to create the three figures, then save the ones you want to choose from.

```python
for figure in (figure_a, figure_b, figure_c):
    figure.save_spec("figures")
```

Then list them in a file, here `figures/panels.json`:

```json
{"version": 1, "panels": [
  {"spec": "first/spec.json", "title": "First analysis"},
  {"spec": "second/spec.json", "title": "Second analysis"},
  {"spec": "third/spec.json", "title": "Third analysis"}
]}
```

```console
finalfigure review figures/analysis-page/spec.json --root figures --library figures/panels.json
```

Paths in the list, and any data files the figures use, are looked up in the `--root` folder. A script
that draws the page again needs that folder too if its figures read files, as in
`page.savefig("page.pdf", root="figures")`. Each figure needs its own ID. Removing a panel changes only
the page: the saved figure and its label positions stay. A panel you add back returns as it was on the page,
until you close the editor. After that it returns as its own file has it. A page keeps at least
one panel.

## Plates from finished panels

Run [A page](#a-page) first to create `figure_a`, `figure_b` and `figure_c`.

A plate places finished panels without scaling them. Give each figure its final size first.
The example saves one panel as `schematic.svg` and reads it back into the second row.

```python
figure_c.size(300, 180, unit="pt").savefig("schematic.svg")

tall = figure_a.size(230, 224, unit="pt")
upper, lower = (figure.size(230, 110, unit="pt") for figure in (figure_b, figure_c))
plate = ff.plate(
    [
        ff.PlateRow([tall, [upper, lower]], gap=8, stack_gap=4),
        ff.PlateRow([ff.read_svg("schematic.svg")], align="center"),
    ],
    width=510.24,
    row_gap=8,
)
ff.savefig(plate, "plate.pdf")
```

A list inside a row is a stack. Letters run a, b, c in reading order, to the left of each
panel or above it (`letters="above"`), in room that `letter_space` keeps free. A row or page
that does not fit raises an error. `ff.read_svg` reads an SVG this package exported, at its
printed size, and refuses one it cannot reproduce exactly. A plate uses the Inter font and
cannot be saved for the editor; use `ff.page()` for that.

## A grid of figures at their own sizes

Run [A page](#a-page) first to create `figure_a`, `figure_b` and `figure_c`.

`ff.compose()` puts figures in a grid and leaves each one as it is, with its own size, theme and
font. It does not line up their plot areas; `ff.page()` does.

```python
assembled = ff.compose([[figure_a, figure_b], [figure_c]], id="assembled", gutter=8, labels="A")
assembled.savefig("assembled.pdf")
```

Rows can have different numbers of figures. Each column is as wide as its widest figure, and
each row as high as its highest. `gutter` is the gap in points. `labels` can be `"a"`, `"A"` or
`"1"`.

## Drawing checks

Run [A page](#a-page) to create `figure_a` and `page`, then
[Plates from finished panels](#plates-from-finished-panels) to create `plate`.

These four checks are off by default. Each raises an error that lists every problem it finds.

```python
figure = figure_a.checks(type_sizes=[7, 8, 14], overlaps=True, trimmed=True)
page = page.checks(type_sizes=[7, 8, 10, 14], image_dpi=300)
ff.check(plate, type_sizes=[7, 8, 14], overlaps=True, trimmed=True)
```

`type_sizes` lists the only sizes text may have, in points. A figure or page that checks them
cannot be enlarged or reduced with `width_pt=`. `overlaps` finds text on top of other text.
`trimmed` finds marks cut off at the edge of their plot area. `image_dpi` finds images with fewer
pixels per printed inch than that; many journals ask for 300. Figures and pages save the checks
they ask for.
