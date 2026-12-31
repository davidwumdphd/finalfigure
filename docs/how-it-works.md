# How it works

## Figure specification

Use `plot.spec()` to inspect a figure’s specification or `plot.to_json()` for a dictionary
you can save as JSON. Call `plot.resolve()` to get the finished drawing.

A figure goes through three steps.

1. **Describe.** Python code builds a specification: data, marks, scales, titles, sizes and
   saved adjustments. It can be saved as `spec.json` and drawn later without the script. The saved file
   holds only the data columns the figure uses, so other columns in your table, such as
   names or notes, stay out of it. The names in a column used as `key`, `color`, `detail` or
   another group are kept, and are also written, unseen, in SVG and HTML files, even without a
   legend. Never use a patient's name or record number there. Outliers, spread readings and rolling
   means also carry the exact readings they come from.
2. **Resolve.** The specification becomes a finished drawing in points. Every letter, line
   and marker has its final position. Text is measured with the real font, so margins and
   labels fit what will be printed.
3. **Export.** SVG, PDF, PNG and HTML are written from that one drawing. The exporters
   place nothing and measure nothing, so all four agree.

Pages work the same way. The page decides the size of each panel first, then each plot is
resolved at that size. Plots are never shrunk to fit, which would shrink their text too.

## Guarantees

- **Same input, same file.** The same data, settings, saved adjustments, fonts and software
  versions give the same file. Layout does not depend on row order, the clock, the locale or
  random numbers. A new version of a font library can change how the letters are stored in a
  file without changing how it looks. PNG files can differ slightly between kinds of computer.
- **Exact sizes.** A figure 3.25 inches wide is 3.25 inches wide, and 7 pt text is 7 pt.
- **Nothing is cut off silently.** A figure whose ink leaves the page raises an error.
  `page_overflow("clip")` allows it on purpose.
- **Manual moves are data.** A dragged label is saved in a small file under its name in the
  data, not its row number, so it survives new data and new layouts.
- **No guessing.** A combination that is not supported raises an error that names the
  problem.

## Tests

`tests/` compares every kind of plot with a recorded drawing, exactly, and some with
independent renderings made with Vega. It checks that a figure gives the same drawing after
saving, after reordering its rows and in a separate process. `uv run pytest` runs everything.
