# Putting panels on a page

Make each panel as in [figure.md](figure.md), without a `.size()`, then place them in rows. Each
is drawn again at its final size, so text stays the same size in every panel.

```python
import finalfigure as ff

survival = (
    ff.Figure({"month": [0, 12, 24, 36], "drug": [100, 81, 65, 52], "control": [100, 58, 34, 20]}, id="survival")
    .add(ff.line(ink="#3969AC", width=1.5), x="month", y="drug")
    .add(ff.line(ink="#64748B", width=1.5), x="month", y="control")
    .add(ff.text(content="Drug", dx=5, align="left", fill="#3969AC", weight=600), x=ff.val(36), y=ff.val(52))
    .add(ff.text(content="Control", dx=5, align="left", fill="#64748B", weight=600), x=ff.val(36), y=ff.val(20))
    .scale(
        x=ff.linear(domain=[0, 36], ticks=[0, 12, 24, 36]),
        y=ff.linear(domain=[0, 100], ticks=[0, 25, 50, 75, 100]),
    )
    .guide(grid="x")
    .guide(axis="x", title="Month")
    .guide(axis="y", title="Survival (%)")
)
responders = (
    ff.Figure({"arm": ["Control", "Drug"], "percent": [31, 62]}, id="responders")
    .add(ff.bar(fill="#A9C5E3"), x="arm", y="percent")
    .guide(grid="x")
    .guide(axis="x", title="")
    .guide(axis="y", title="Responders (%)")
)

page = (
    ff.page(id="figure-2", size=(180, 74), margins=1, row_gap=5, unit="mm", labels="a", label_size=9)
    .row([survival, responders], widths=[112, 60], height=64, gap=6, unit="mm")
    .checks(overlaps=True, trimmed=True)
)
page.save_spec("figures")  # first: it stops if a person changed the page in `finalfigure review`
page.savefig("figure-2.pdf")
page.savefig("figure-2.svg")
page.savefig("check.png", dpi=200)
```

## Sizes

- **Width:** the widths, gaps and side margins of a row add up to the page width.
- **Height:** each row also needs 6.4 mm for panel letters of up to 10 points. Two rows
  of 60 mm with `row_gap=5` and `margins=1` need 60 + 60 + 2 x 6.4 + 5 + 2 = 140 mm.
- **Journals:** use the width the journal asks for. Common ones are 85 to 90 mm for one column
  and 170 to 185 mm for two.
- **Letters:** `labels="a"` or `labels="A"`. They are bold.
- **Titles:** `.row(..., titles=["Survival", "Response"])` writes one after each letter.

## Panels in a row

When all the panels in a row have the same width, their plot areas do too, so one panel with long
row names squeezes the others. Give those panels different widths, such as 96 and 78. Panels in a row
always line up at the top and bottom.

Use the same widths in every row, so that the letters line up down the page.

Every panel needs its own `id`. Give a group the same color in every panel by defining the
colors once, at the top of the script.

## Images

`ff.image("gel.png", id="gel", width=3)` makes a panel from a PNG or JPEG file. Set the row's
height to the image's proportions, or it leaves empty space. `label=` names it in the top left corner,
and `pixel_size=` with `scale_bar=` draws a scale bar. Ask for the pixel size; never guess it.
`.checks(image_dpi=300)` on the page reports images with too few pixels for their printed size.
`margins=(left, right, top, bottom)`, in points, makes room for lane names, which are `ff.text` layers
placed by pixel from the top left corner.

## Legends for the paper

Write one sentence per letter that says what the panel shows. Then say what the points, lines,
boxes and bars are, and how many observations there are. Name the interval or error bar. Leave
a marked gap for anything the data do not say, such as "[assay day]".

`finalfigure assemble FOLDER --captions captions.md` shows each SVG in a folder on a manuscript
page with its legend. Each legend goes under a `## Figure 2` heading.
