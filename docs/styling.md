# Styling

Themes, palettes, reusable project styles and fonts. The default look is described in [STYLE.md](STYLE.md).

## Themes

Use `plot.theme(...)` for a plot or `page.theme(...)` for all panels on a page.
For fine adjustments, `plot.style(...)` and `page.style(...)` take sizes in points.
See the reference for the required scales and frame.

| Theme | Look |
|---|---|
| `house` | The default: 7 pt labels, 8 pt axis titles, slate text and nine colors |
| `house_dots` | `house`, with a heavier outline on dots |
| `publication` | 9 pt labels, 10 pt axis titles and thinner axes |
| `presentation` | 13 pt labels and 15 pt axis titles, for slides |
| `monochrome` | `publication` with black ink and one color for groups, black |
| `editorial` | `publication` with slate axes and four colors: blue, crimson, navy, grey |
| `nature` | `house`, with 6 pt labels and 7 pt axis titles |
| `science` | `house`, with 8 pt labels and axis titles |
| `nejm` | Bold axis titles, no gridlines, open dots, plain square bars and its own colors, starting with red and blue |
| `default` | The original look, with 9 pt labels and heavier axes |

Choose one with `plot = plot.theme("publication")`. A saved figure keeps the theme it names. Marks and
colors you set yourself stay as you set them.

`monochrome` has one color, so give each group its own layer with its own point shape or line
dash. Box plots, violins, sinas and fits keep their own colors in every theme; set `fill` or draw the
layers yourself for black. The grey in `editorial` is faint on white; label a fourth group directly.

Axes show tick marks by default, including next to category rows and under rotated labels.
A theme or journal style can hide them. Your axis settings take precedence, whether
finalfigure chooses the frame and scales or you set them yourself.

Use `plot = plot.guide(axis="y", ticks=False)` to hide the marks and keep the labels.
For category rows, this also hides the vertical axis line. Set `ticks=True` to show them again.
On a single plot, setting a tick length or width also overrides a theme that hides ticks.
For example, `plot = plot.guide(axis="y", tick_length=5, tick_width=1.3)` draws y-axis ticks
5 points long and 1.3 points wide.

### Journal styles

`nature` follows the sizes Nature asks for, and `science` those of Science Advances. On a page,
they also letter the panels:

```python
import finalfigure as ff


def panel(name):
    rows = {"dose": [1, 2, 3], "response": [2, 4, 3]}
    return ff.Figure(rows, id=name).add(ff.point(), x="dose", y="response")


page = ff.page(id="figure-1", size=("nature-two-column", 60), margins=2, unit="mm").row(
    [panel("left"), panel("right")], widths=[86, 86], height=48, gap=7, unit="mm"
).theme("nature")
```

| | `nature` | `science` |
|---|---|---|
| Panel letters | Bold lowercase, 8 pt | Bold capitals, 9 pt |
| `-one-column` width | 89 mm | 90 mm |
| `-two-column` width | 183 mm | 184 mm |
| Highest figure that leaves room for a caption | 170 mm | 199 mm |

A single figure takes the same names: `panel("one").theme("nature").size("nature-one-column", 60, unit="mm")`.
Sizes you set yourself in a layer stay as you set them. Panel titles given to `.row()` are the size
of the letters, 8 or 9 pt; Nature asks for at most 7 pt in text other than letters. The numbers are based on the author guides of
Nature and Science Advances in December 2026, so check the journal's current guide before you
submit. The text is in Inter. For Arial or Helvetica, supply the files (see [Custom fonts](#custom-fonts)).

To match caption titles and panel labels to the journal while keeping your prose intact, see
[Figure names for a journal](review-pages.md#figure-names-for-a-journal).

`nejm` looks like a figure in the New England Journal of Medicine. On a page it adds bold capital
letters, a frame, and lines between the panels:

```python
trial = ff.page(id="trial", size=(6.5, 2.7), margins=0.08, labels="a").row(
    [panel("survival"), panel("score")], widths=[3.1, 3.1], height=2.2, gap=0.14,
    titles=["Relapse-free Survival", "Symptom Score"],
)
trial.savefig("our-look.pdf")
trial.theme("nejm").savefig("nejm-look.pdf")
```

The journal publishes no sizes or fonts for figures that we could find, so this style follows its
printed figures. It has no named widths, and it does not change captions. finalfigure is not
connected with any of these journals.

## Palettes

```python
import finalfigure as ff

plot = ff.Figure({"x": [1, 2, 3, 4, 5], "y": [2, 4, 3, 5, 4], "group": list("ABCDE")}).add(
    ff.point(), x="x", y="y", color="group"
)
colors = ff.palette("carto_prism", 5)
plot = plot.scale(color=ff.categorical("group", levels=list("ABCDE"), range=colors))
```

| Palette | Kind | Colors or stops |
|---|---|---:|
| `okabe_ito` | Categorical | 7 |
| `carto_prism` | Categorical | 12 |
| `carto_bold` | Categorical | 12 |
| `carto_safe` | Categorical | 12 |
| `tableau10` | Categorical | 10 |
| `tableau20` | Categorical | 20 |
| `redblue` | Continuous | 11 |
| `redblue_soft` | Continuous | 7 |

`ff.palette_names(kind="categorical")` lists the names. Colors come in a fixed order, and asking
for more than a palette has raises an error. Sample a continuous palette with `n=`; red is low
and blue is high unless you pass `reverse=True`.

A row with a blank group name raises an error. `ff.categorical(..., blank="skip")` leaves those
rows out instead. The source and terms of each palette are in `THIRD-PARTY.txt`, which ships with
the package.

## Project style profiles

Give each group its color once, then reuse the profile in every figure. A group keeps its color
when others are missing or the rows are in another order. A name that is not in the profile
raises an error.

```python
import finalfigure as ff

project_style = ff.StyleProfile(
    theme="publication",
    factors={
        "group": ff.FactorStyle(
            levels=["A", "B", "C", "D", "E"],
            colors="okabe_ito",
            legend="observed",  # "complete" also lists groups with no data
            title="Group",
        ),
    },
    continuous={
        "effect": ff.ContinuousStyle(
            domain=(-5, 5), colors="redblue", midpoint=0,
            ticks=(-5, 0, 5), tick_labels=("-5 units", "0", "5 units"),
        ),
    },
)

plot = (
    ff.Figure({"x": [1, 2, 3], "y": [0.2, 0.6, 0.8], "group": ["A", "C", "E"]})
    .add(ff.point(), x="x", y="y", color="group")
    .profile(project_style)
)

project_style.save("project-style.json")
same_style = ff.StyleProfile.load("project-style.json")
plot.save_spec("figures")
```

Apply a profile after adding layers. It sets the theme, the color scale of any column it names,
and the default point size and line width. What you set yourself wins, before or after. The
choices are saved in the figure, so it draws later without the profile.

If the data are in a file, name its folder: `.profile(project_style, root="data")`. For a color
column that a fit or summary creates, pass the scale yourself:
`plot = plot.scale(color=project_style.factors["group"].scale("group"))`.

A `midpoint` puts the palette's middle color at that value, which must be the middle of the
`domain`.

## Custom fonts

Figures use the bundled Inter font by default. To use another family, supply a regular
font file and a file for each additional weight you need. Replace the paths below with
your own files.

For a standalone plot, set the font on the plot.

```python
import finalfigure as ff

fonts = ("fonts/SourceSans-Regular.ttf", "fonts/SourceSans-Bold.ttf")
plot = ff.Figure({"x": [1.0, 2.0], "y": [0.4, 0.8]}).add(ff.point(), x="x", y="y")
plot = plot.font(*fonts)
plot.savefig("custom-font.svg")
```

**On a page, the page font replaces each plot's font.** Set it on the page even if you
already set it on the plot. Add this to the example above to use the same family for
the plot and its bold panel letter.

```python
page = ff.page(size="letter", margins=0.75, labels="A")
page = page.row([plot], widths=[3.25], height=2.5)
page = page.font(*fonts)
page.savefig("custom-font-page.pdf")
```

Paths start from the folder you run the script in, or from `root=`. The figure stores each path
with a fingerprint of the file, and raises an error if the file is missing or has changed. To open
a saved figure from the folder you work in, add `--root .` to `finalfigure render` or
`finalfigure review`.

A figure uses one font family, in TTF or OTF files with one weight each. Variable fonts, web
fonts, italics, right-to-left scripts and ligatures are not supported; kerning is.

Exported files carry the letters they use, so they look right anywhere. To edit the text of a
PDF in Illustrator, install the font on that computer first, including Inter.
