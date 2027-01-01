# finalfigure

[Website](https://davidwumdphd.github.io/finalfigure/) · [Docs](https://davidwumdphd.github.io/finalfigure/docs.html) · [API reference](https://davidwumdphd.github.io/finalfigure/api.html) · [Help](https://davidwumdphd.github.io/finalfigure/help.html)

![finalfigure turns a table into a labeled plot, lays out four panels, rearranges them and compares two versions](https://raw.githubusercontent.com/davidwumdphd/finalfigure/main/demos/trailer/finalfigure.webp)

`finalfigure` is a Python package for making publication figures from data to finished
page, without a trip through Illustrator. Text, line widths and panel sizes come out at
their exact printed size, and the same code, data and software versions give the same file
every time.

- **Plots:** points, lines, bars, areas, intervals, histograms, sina and box plots,
  regressions, survival and dose-response curves, contours and facets. Images such as
  micrographs and blots too.
- **Pages:** panels lined up in rows at exact widths, with panel letters.
- **Journal styles:** one line gives a page the look of Nature, Science or NEJM.
- **Labels:** placed automatically. Drag one in the browser and its new position is saved
  with the figure.
- **Files:** PDF and SVG with editable text, plus PNG and self-contained HTML.
- **Checks:** a figure whose text runs off the page raises an error instead of being cut.
- **Extensions** let you share a custom plot as a Python package. Collaborators can
  resize and export the saved figure with finalfigure alone.

It is an early release: function names and saved files may still change.

## Install

Python 3.12 or later:

```console
pip install finalfigure
```

For PNG export, use this command instead.

```console
pip install "finalfigure[png]"
```

## First figure

```python
import finalfigure as ff

plot = (
    ff.Figure(
        {
            "dose": [1, 2, 3, 4, 1, 2, 3, 4],
            "response": [0.31, 0.48, 0.66, 0.83, 0.28, 0.33, 0.39, 0.42],
            "group": ["Drug"] * 4 + ["Placebo"] * 4,
        },
        id="dose-response",
    )
    .size(3.25, 2.5, unit="in")
    .add(ff.line(), x="dose", y="response", color="group")
    .add(ff.point(), x="dose", y="response", color="group")
    .guide(axis="x", title="Dose (mg)")
    .guide(axis="y", title="Response")
)

plot.savefig("dose-response.pdf")
plot.savefig("dose-response.svg")
```

Data can be a dictionary of columns, a list of rows, or a pandas DataFrame. Scales, tick
marks, colors and the legend are worked out from the data; set any of them yourself when
the figure needs it.

PNG needs the `png` extra from the install step.

## Two panels on a page

Add this below the first figure:

```python
bars = (
    ff.Figure({"group": ["Drug", "Placebo"], "responders": [62, 31]}, id="responders")
    .add(ff.bar(), x="group", y="responders")
    .guide(axis="y", title="Responders (%)")
)

page = (
    ff.page(id="figure-1", size="letter", margins=0.75, unit="in", labels="A")
    .row([plot, bars], widths=[3.25, 3.25], height=3.0, gap=0.5, unit="in")
)
page.save_spec("figures")  # writes figures/figure-1/spec.json
page.savefig("figure-1.pdf")
```

Each plot is drawn again at its final size, so type and line widths stay the same in every
panel. To rearrange the panels, change their order in the code, or open the saved page in
the browser:

```console
finalfigure review figures/figure-1/spec.json
```

Labels can be dragged there too, once they have an ID and a file for their positions:
[Moving labels](https://github.com/davidwumdphd/finalfigure/blob/main/docs/annotations.md)
shows how. If you changed the page in the browser, running the script again stops at `save_spec`
with an error instead of discarding your changes. Keep that line first, so that it stops before
the PDF is written again. Labels you moved stay where you put them.

## Examples

| | |
|---|---|
| ![Clinical trial](https://raw.githubusercontent.com/davidwumdphd/finalfigure/main/examples/gallery/figures/figure-2.png) | ![Cell atlas](https://raw.githubusercontent.com/davidwumdphd/finalfigure/main/examples/gallery/figures/figure-3.png) |
| ![Daily rhythms](https://raw.githubusercontent.com/davidwumdphd/finalfigure/main/examples/gallery/figures/figure-1.png) | ![Patient flow](https://raw.githubusercontent.com/davidwumdphd/finalfigure/main/examples/gallery/figures/figure-6.png) |

The [gallery](https://github.com/davidwumdphd/finalfigure/tree/main/examples/gallery) has
42 plots and figures with their code, from a four-line bar chart to a cell atlas. The data are
simulated or computed.

## Commands

| Command | Use |
|---|---|
| `finalfigure render spec.json -o figure.pdf` | Draw a saved figure without its script |
| `finalfigure review spec.json` | Move labels and rearrange panels in the browser |
| `finalfigure compare old new` | Show two folders of SVG figures side by side, with boxes around what differs |
| `finalfigure assemble figures --captions captions.md` | Preview SVG figures on manuscript pages with their captions |
| `finalfigure skill` | Teach your AI agent to use finalfigure |

## Working with AI agents

Run `finalfigure skill` once, and again after upgrading. It copies a set of instructions to
`~/.claude/skills` and `~/.agents/skills`, where Claude, Codex and other agents look for them. Then
ask for a figure, a multi-panel page, a reviewer's change or your lab's style in plain words. Add
`--project` to keep the instructions in the current folder.

An agent writes and checks figures the same way you do, and `finalfigure compare` shows you what
it changed.

## Guides

- [Charts](https://github.com/davidwumdphd/finalfigure/blob/main/docs/charts.md): common charts and their options
- [Pages](https://github.com/davidwumdphd/finalfigure/blob/main/docs/pages.md): multi-panel figures and size presets
- [Styling](https://github.com/davidwumdphd/finalfigure/blob/main/docs/styling.md): themes, palettes, project styles and fonts
- [Moving labels](https://github.com/davidwumdphd/finalfigure/blob/main/docs/annotations.md): saved adjustments
- [Export](https://github.com/davidwumdphd/finalfigure/blob/main/docs/export.md): file types, printed size and page checks
- [Comparing and assembling](https://github.com/davidwumdphd/finalfigure/blob/main/docs/review-pages.md): the two read-only pages
- [Extensions](https://github.com/davidwumdphd/finalfigure/blob/main/docs/extensions.md) with examples for [forest plots](https://github.com/davidwumdphd/finalfigure/tree/main/examples/extensions/forest) and [paired comparisons](https://github.com/davidwumdphd/finalfigure/tree/main/examples/extensions/comparisons)
- [How it works](https://github.com/davidwumdphd/finalfigure/blob/main/docs/how-it-works.md): design and guarantees

## When to use something else

finalfigure covers static 2D figures and refuses what it cannot draw correctly. Use
ggplot2, Matplotlib or another library for exploratory plots, maps, 3D, animation or
interactive charts. Panels that span rows and shared legends across plots are not
supported yet.

## Inspiration

finalfigure was built from the ground up, with ideas from packages we admire:

- [ggplot2](https://ggplot2.tidyverse.org/): building a plot from data, layers, scales and facets
- [Matplotlib](https://matplotlib.org/): embedding fonts in PDFs so that text stays editable
- [Vega and Vega-Lite](https://vega.github.io/): working out the whole drawing before exporting it
- [Makie](https://makie.org/): measuring text with real fonts and lining up panels
- [D3](https://d3js.org/) and [Observable Plot](https://observablehq.com/plot/): scales and clean axis ticks. Our tick calculation is
  D3's, translated to Python
- [seaborn](https://seaborn.pydata.org/): describing a plot as a chain of short steps
- [Bokeh](https://bokeh.org/) and [Plotly](https://plotly.com/python/): checked settings and clear error messages
- [Lets-Plot](https://lets-plot.org/) and [Typst](https://typst.app/): settling a layout in a few fixed steps
- [ggrepel](https://ggrepel.slowkow.com/): lines that connect labels to their points

We also learned from [Altair](https://altair-viz.github.io/), [plotnine](https://plotnine.org/),
[Apache ECharts](https://echarts.apache.org/), [Highcharts](https://www.highcharts.com/) and
[adjustText](https://github.com/Phlya/adjustText).

## How to cite

If you use finalfigure in a paper, please cite the version you used. Citation is optional.

> Wu D. *finalfigure* (version 0.1.1) [Python package]. https://github.com/davidwumdphd/finalfigure

[Citation metadata](https://github.com/davidwumdphd/finalfigure/blob/main/CITATION.cff)

If you used the default palette, please credit CARTO separately.

> Colors adapted from [CARTOColors Bold](https://github.com/CartoDB/CartoColor) by CARTO
> ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).

## License

The [MIT license](https://github.com/davidwumdphd/finalfigure/blob/main/LICENSE) requires
you to keep the copyright and permission notices in copies or substantial portions of
the software. The package includes
the Inter typeface and color palettes by CARTO, Cynthia Brewer (http://colorbrewer.org/),
Masataka Okabe and Kei Ito, and Tableau, and tick code translated from D3. Their sources and terms are in
[THIRD-PARTY.txt](https://github.com/davidwumdphd/finalfigure/blob/main/src/finalfigure/assets/THIRD-PARTY.txt).
