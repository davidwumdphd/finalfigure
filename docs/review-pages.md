# Comparing and assembling figures

Two local pages for checking finished SVG files. Both only read.

## Comparing two sets of figures

`finalfigure compare` checks revised figures against accepted ones. It opens a local
page with each figure's old and new SVG side by side, and prints the link:

```console
finalfigure compare accepted revised
finalfigure compare accepted revised --host 0.0.0.0 --port 8767
```

Files match by name, and the page lists any that are in only one folder. Main figures come
before extended and supplementary ones, and a panel such as `figure-3a` is listed under
`figure-3`. Reload the page after rebuilding a figure. Click a figure to open it at full
size. The Highlight Changes switch, or the space bar, shows what differs.

| Status | Meaning |
|---|---|
| Match | No pixel differs by more than 4 of 255 color levels |
| N differences | Groups of pixels that differ, in solid boxes |
| N tiny shifts | Movement of two pixels or less, or a faint color change, in dashed boxes |
| size differs | The width or height changed |
| Check failed | A file could not be drawn; the error is shown |

Pixels are measured with the old figure drawn 2,040 pixels wide, so two pixels is 0.5 pt on a
figure 510 pt wide. A faint color change is 16 of 255 color levels or less. The check cannot tell
it from a small movement, so look at tiny shifts when color matters.

The command only reads the two folders and serves only the matched figures. It has no
password: `--host 0.0.0.0` lets any device that can reach this machine see them.

## Figures on manuscript pages

`finalfigure assemble` shows each SVG in a folder on a US Letter page with 1 inch margins,
with its caption underneath:

```console
finalfigure assemble figures --captions captions.md
```

A figure keeps its printed size and shrinks only when it is wider than 6.5 inches. A caption
that does not fit moves to a second page. View the pages in one column or two at a time, at
full size or fitted to the window. Printing prints the marked figure, or the left one of two.

The captions file is Markdown with one `## ` heading per figure:

```markdown
## Extended Data Figure 4

Changed: a note to the authors, not shown.

**Extended Data Fig. 4 | Title.**
**a,** Text with *italics* and an escaped star, \*.
```

A heading matches a filename when they differ only in punctuation, case and the word "figure"
or "fig", so this one finds `extended-data-4.svg`. Lines above the caption that start with
`Changed:`, `Published as:` or `Pending:` are hidden. Repeat the prefix on each line of a
multi-line note. An unmarked continuation appears in the printed caption. Pages follow
the order of the captions, and the page lists SVGs without a caption and captions without an
SVG. Leave out `--captions` to show every SVG in the folder.

### Figure names for a journal

```console
finalfigure assemble figures --captions captions.md --journal science --save-captions science.md
```

`--journal` formats figure titles and panel labels. **You control all references in the prose.**
If the numbers change, check those references yourself. `--save-captions` writes a new file and
never overwrites an existing one.

Give each figure its number once in the `##` heading. Start its title with `**Fig. |`.
Put `### Panel` on a line by itself before each panel description, in drawing order.
Choose `--journal nature` or `--journal science` before printing. Without it, the viewer
leaves the title and panel placeholders unnumbered.

```markdown
## Extended Data Figure 4

**Fig. | Response over time.**
### Panel
Daily means.
### Panel
Changes from baseline. See Fig. 1a for the counts.

## Supplementary Figure 1

**Fig. | Individual measurements.**
```

| Part | `nature` | `science` |
|---|---|---|
| First title | **Extended Data Fig. 4 \| Response over time.** | **Fig. S4. Response over time.** |
| First panel | **a,** Daily means. | (**A**) Daily means. |
| Second panel | **b,** Changes from baseline. | (**B**) Changes from baseline. |
| Reference in the second panel | See Fig. 1a for the counts. | See Fig. 1a for the counts. |
| Next title | **Supplementary Fig. 1 \| Individual measurements.** | **Fig. S5. Individual measurements.** |

The original `##` headings stay in the file so the drawings still match when you reopen it.
Science numbers supplementary figures after the highest Extended Data heading, even if your
file skips some numbers. Nature uses Extended Data for a single set of extra figures and
keeps the two sets separate when both are present.

Existing numbered titles such as `**Fig. 1 | Title.**` also work at the start of a caption.
The saved file keeps panel headings such as `### **a,**` or `### (**A**)`, so you can move
panels and switch journals again. The assembled page shows each letter beside its description.
Inline labels and references stay as written. To number an existing panel automatically,
replace its inline label with a `### Panel` heading.

The drawing itself gets panel letters from its page theme. Draw it again with
`.theme("science")` or `.theme("nature")` to match the captions. See
[Journal styles](styling.md#journal-styles).

`--host`, `--port` and the read-only rules are the same as for `finalfigure compare`. With `--host`,
others on your network can also download the PDF and PNG files that share an SVG's name, and the page
shows them the folder's path.
