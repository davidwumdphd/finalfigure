# Changelog

## Unreleased

- A guide to writing Python extensions and two example packages for finalfigure
  0.1.0. They draw forest plots, paired measurements and group intervals.
- The release check builds the examples and reopens their figures in a clean
  environment without the extensions.
- Brackets can keep their hook length and offset in points when a figure resizes.
  If a bracket with a fixed hook length or a nonzero offset crosses text,
  finalfigure now identifies the affected label.
- Single plots can display formatted value columns next to each row, as facets do.
- Tick marks now appear by default even when you set the frame and both scales.
  Older figures may gain ticks beside category rows or under rotated category labels.
  Use `ticks=False` on the affected axis to restore the previous appearance.
  Axis settings override the theme or journal style, including on shared facet axes.

## 0.1.0

First public release.

- Plots: points, lines, bars, areas, intervals, histograms, densities, violin, sina and box
  plots, regressions, survival and dose-response curves, contours, color scales and
  shared-scale facets.
- Panels from PNG and JPEG images, with labels and scale bars.
- Pages with exact panel sizes, aligned plot areas and panel letters.
- Styles that follow Nature, Science and NEJM figures, and other themes and palettes.
- SVG, PDF, PNG and HTML export from one resolved drawing.
- `render`, `review`, `compare` and `assemble` commands, and `skill`, which teaches an AI agent
  to use the package.
