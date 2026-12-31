# Export

Files, printed size and the check that nothing runs off the page.

## Files

`plot.savefig("figure.pdf")` writes a PDF, SVG, PNG or HTML file, by its ending. All four show
the same drawing. Text in PDF and SVG files stays editable, and an HTML file needs nothing else
to open. The `dpi` option applies only to PNG. Omit it when saving PDF, SVG or HTML.

## Print width

A figure prints at the size you gave it. To enlarge or reduce the finished drawing, give a
width in points (72 to the inch):

```python
import finalfigure as ff

plot = ff.Figure({"dose": [1, 2, 3], "effect": [2, 5, 4]}).add(ff.line(), x="dose", y="effect")
pdf = plot.to_pdf(width_pt=260)
svg = plot.to_svg(width_pt=260)
```

Text and lines scale with everything else. To keep their size, set the figure's own size
with `plot = plot.size(3.6, 2.5)`, then export without `width_pt`.

## PNG

Install PNG support with `python -m pip install "finalfigure[png]"`. PNG files have a
transparent background and default to 144 dots per inch (dpi). For 300 dpi, use
`plot.savefig("figure.png", dpi=300)`. The same figure gives an identical PNG each time on one
kind of computer. Another kind may differ slightly.

## Nothing off the page

A figure whose text or marks run off the page raises an error instead of being cut. Automatic
margins make room for the axes and legend. Margins you set with `.frame(...)` are exact, so
leave room yourself:

- Slanted axis labels, as in `.guide(axis="x", label_angle=-45)`, need room below for the
  longest label and on the left for the first one.
- A legend in rows, as in `.guide(legend="color", orient="top-grid")`, starts 40 pt above the
  plot. It needs a frame; begin with `top=44`.

To let artwork run off the page on purpose, use the `plot` from
[Print width](#print-width) or a figure of your own.

```python
clipped = plot.page_overflow("clip")
```

This is saved with the figure. Marks outside an axis range you set are cropped at the plot area
when you also set the frame. Otherwise they raise an error. A bar past its axis, or an area taller
than its axis, always raises one, because a cropped bar or area shows a wrong amount.
