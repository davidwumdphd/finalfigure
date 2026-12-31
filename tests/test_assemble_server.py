"""Caption matching and path safety of ``finalfigure assemble``."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from finalfigure.assembleserver import Assembly, _caption_html, pair_captions, read_captions
from finalfigure.cli import main
from finalfigure.figureserver import RequestError
from finalfigure.journals import rename_captions

SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>'


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    figures = tmp_path / "figures"
    figures.mkdir()
    for name in ("figure-10.svg", "figure-2.svg", "figure-2a.svg", "extended-data-2.svg"):
        (figures / name).write_text(SVG, encoding="utf-8")
    (figures / "figure-2.pdf").write_bytes(b"%PDF")
    (figures / "figure-2a.pdf").write_bytes(b"%PDF")
    (figures / "notes.txt").write_text("private", encoding="utf-8")
    (tmp_path / "captions.md").write_text(
        "# Captions\n\nPreamble.\n\n"
        "## Extended Data Fig. 2\n\n**ED 2.** First.\n\nSecond.\n\n"
        "## Figure 2\n\nChanged: a note.\n\n**Fig. 2.** Text.\n\n"
        "## Figure 9\n\nNo drawing.\n",
        encoding="utf-8",
    )
    return figures


def test_notes_above_a_caption_are_left_out(folder: Path) -> None:
    captions = read_captions((folder.parent / "captions.md").read_text(encoding="utf-8"))

    assert captions == {
        "Extended Data Fig. 2": "**ED 2.** First. Second.",
        "Figure 2": "**Fig. 2.** Text.",
        "Figure 9": "No drawing.",
    }


def test_only_labeled_lines_above_a_caption_are_notes() -> None:
    text = "## Figure 1\n\nPending: a note.\nAn introduction.\n\n**a,** Text.\nChanged: kept.\n"

    assert read_captions(text) == {"Figure 1": "An introduction. **a,** Text. Changed: kept."}


def test_numbers_are_not_run_together() -> None:
    names = {"figure-12.svg", "figure-1-2.svg", "extended_data_fig_3a.svg"}
    captions = {"Figure 1.2": "A.", "Figure 12": "B.", "Extended Data Figure 3a": "C."}

    assert [figure.name for figure in pair_captions(names, captions).figures] == [
        "figure-1-2.svg",
        "figure-12.svg",
        "extended_data_fig_3a.svg",
    ]
    assert pair_captions({"figure-12.svg"}, {"Figure 1.2": "A."}).no_figure == ["Figure 1.2"]


def test_captions_match_figures_and_report_the_rest(folder: Path) -> None:
    pages = Assembly(folder, folder.parent / "captions.md").pages()

    assert [(figure.name, figure.title) for figure in pages.figures] == [
        ("extended-data-2.svg", "Extended Data Fig. 2"),
        ("figure-2.svg", "Figure 2"),
    ]
    assert pages.no_caption == ["figure-2a.svg", "figure-10.svg"]
    assert pages.no_figure == ["Figure 9"]


def test_every_figure_shows_without_captions(folder: Path) -> None:
    names = [figure.name for figure in Assembly(folder).pages().figures]

    assert names == ["extended-data-2.svg", "figure-2.svg", "figure-2a.svg", "figure-10.svg"]


def test_ambiguous_captions_are_refused() -> None:
    with pytest.raises(ValueError, match="two captions are for 'Fig. 1'"):
        read_captions("## Figure 1\n\nA.\n\n## Fig. 1\n\nB.\n")
    with pytest.raises(ValueError, match="fig-1.svg and figure-1.svg both match"):
        pair_captions({"figure-1.svg", "fig-1.svg"}, {"Figure 1": "A."})


def test_caption_markup_is_limited_and_escaped() -> None:
    caption = r"**a,** *P* <0.05 & 5 * 3; \*\*\* is strong. <script>"

    assert _caption_html(caption) == (
        "<b>a,</b> <i>P</i> &lt;0.05 &amp; 5 * 3; &#42;&#42;&#42; is strong. &lt;script&gt;"
    )
    for key in ("* p = 0.05, ** p = 0.01, *** p = 0.001", "*p = 0.05, **p = 0.01, ***p = 0.001", "a* b** c***"):
        assert _caption_html(key) == key
    assert _caption_html("***a*** **b *c* d**") == "<i><b>a</b></i> <b>b <i>c</i> d</b>"
    assert _caption_html("**a,** *P < 0.05, **P < 0.01. **b,** *TP53*.") == (
        "<b>a,</b> *P &lt; 0.05, **P &lt; 0.01. <b>b,</b> <i>TP53</i>.")
    assert _caption_html("**P* < 0.05, ***P* < 0.01. **b,** HLA-A*02 and B*07.") == (
        "*<i>P</i> &lt; 0.05, **<i>P</i> &lt; 0.01. <b>b,</b> HLA-A*02 and B*07.")


def test_only_shown_figures_and_their_other_formats_are_served(folder: Path) -> None:
    assembly = Assembly(folder, folder.parent / "captions.md")

    assert assembly.figure("figures", "figure-2.svg") == SVG.encode()
    assert assembly.figure("figures", "figure-2.pdf") == b"%PDF"
    for name in ("figure-2a.svg", "figure-2a.pdf", "notes.txt", "figure-2.png", "../captions.md"):
        with pytest.raises(RequestError, match="no figure at"):
            assembly.figure("figures", name)
    with pytest.raises(RequestError, match="no figure at"):
        assembly.figure("other", "figure-2.svg")


def test_a_format_that_links_out_of_the_folder_is_refused(folder: Path) -> None:
    (folder / "figure-2.png").symlink_to(folder.parent / "captions.md")

    with pytest.raises(RequestError, match="links to a file outside"):
        Assembly(folder).figure("figures", "figure-2.png")


def test_a_missing_captions_file_is_reported(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["assemble", str(folder), "--captions", str(folder / "missing.md")]) == 1
    assert "missing.md" in capsys.readouterr().err


def test_figure_numbers_come_from_headings_and_panel_letters_from_order() -> None:
    source = """# Captions

See Fig. 1a.

## Figure 1

Changed: formerly Extended Data Fig. 42.

**Fig. | Response in Fig. 3a.**
### Panel
Cells. See Fig. 1b, **b** and (**B**).
### Panel
Dots as in **a**, **P** = 0.02 (Extended Data Fig. 99a,b).

## Extended Data Fig. 2

**Extended Data Fig. 2 | Weeks.** As in Fig. 1b, n = 5, and Supplementary Figs. 1 and 3.

## Supplementary Fig. 1

**Supplementary Fig. 1 | Rest.**
### Panel
Fig. 1a, c and d.
"""
    science = """# Captions

See Fig. 1a.

## Figure 1

Changed: formerly Extended Data Fig. 42.

**Fig. 1. Response in Fig. 3a.**
### (**A**)
Cells. See Fig. 1b, **b** and (**B**).
### (**B**)
Dots as in **a**, **P** = 0.02 (Extended Data Fig. 99a,b).

## Extended Data Fig. 2

**Fig. S2. Weeks.** As in Fig. 1b, n = 5, and Supplementary Figs. 1 and 3.

## Supplementary Fig. 1

**Fig. S3. Rest.**
### (**A**)
Fig. 1a, c and d.
"""
    nature = rename_captions(source, "nature")
    assert "**Fig. 1 | Response in Fig. 3a.**\n### **a,**\nCells." in nature
    assert "### **b,**\nDots as in **a**" in nature
    assert rename_captions(source, "science") == science
    assert rename_captions(science, "science") == science
    assert rename_captions(science, "nature") == nature
    assert rename_captions(nature, "science") == science


@pytest.mark.parametrize("journal", ["nature", "science"])
def test_unmarked_prose_is_unchanged_even_when_it_looks_like_labels(journal: str) -> None:
    text = """## Figure 1

Fig. 1a repeated in Fig. 2. See
Fig. S1 for details. **a,** as above. See (**A**) and **B**.
See
(**B**) for details. The values in
**a,** followed by b.
**P** values are two-sided. **n** denotes samples.

## Figure 2

**Extended Data Fig. 1** repeated with a second cohort.
See **Fig. 2 | a reference.** Fig. 3. Another sentence.

## Notes

**Fig. 1 | Example.**
"""
    assert rename_captions(text, journal) == text


def test_a_citation_cannot_create_an_extended_data_figure() -> None:
    text = "## supplementary-1\n\nPending: Fig. 3.\n\nSupplementary Fig. 1 | Two. See Extended Data Fig. 99.\n"
    science = rename_captions(text, "science")
    assert science == text.replace("Supplementary Fig. 1 |", "Fig. S1 |")
    assert rename_captions(science, "science") == science


def test_panel_lines_follow_their_position_even_after_a_move() -> None:
    text = "## Figure 2\n\n### **b,**\nSecond. See **a**.\n### **a,**\nFirst. See (**B**).\n"
    assert rename_captions(text, "science") == (
        "## Figure 2\n\n### (**A**)\nSecond. See **a**.\n### (**B**)\nFirst. See (**B**).\n"
    )


def test_supplemental_title_follows_its_heading_after_a_utf8_signature() -> None:
    first = "\ufeff## Extended Data Figure 4\r\n\r\n**Fig. | First.**\r\n"
    second = "## Supplemental Figure 1\n\n**Supplemental Fig. 1 | Next.** See Supplemental Fig. 1."
    text = first + second
    saved = rename_captions(text, "science")
    assert saved == first.replace("Fig. |", "Fig. S4.") + second.replace("Supplemental Fig. 1 |", "Fig. S5.")
    assert list(read_captions(text)) == list(read_captions(saved)) == ["Extended Data Figure 4", "Supplemental Figure 1"]
    assert rename_captions(saved, "science") == saved


def test_browser_and_saved_captions_preserve_counts_and_references(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("finalfigure.figureserver.serve", lambda *args, **kwargs: None)
    captions, saved = tmp_path / "captions.md", tmp_path / "science.md"
    (tmp_path / "supplementary-1.svg").write_text(SVG)
    prose = "In Supplementary Figs. 1–2, 6 and 8 organoids were analyzed. See Fig. 1a."
    inventory = "## Extended Data Fig. 2\r\n\r\n" + "".join(
        f"## Supplementary Fig. {i}\r\n\r\n" for i in range(8, 0, -1)
    )
    source = inventory + f"**Fig. | Title.**\r\n### Panel\r\n{prose}"
    captions.write_bytes(source.encode())
    assert main(["assemble", str(tmp_path), "--captions", str(captions),
                 "--journal", "science", "--save-captions", str(saved)]) == 0
    assert saved.read_bytes() == (inventory + f"**Fig. S3. Title.**\r\n### (**A**)\r\n{prose}").encode()
    for path in (captions, saved):
        view = Assembly(tmp_path, path, "science")
        figure, = view.pages().figures
        assert figure.title == "Fig. S3"
        assert figure.caption == f"**Fig. S3. Title.** (**A**) {prose}"
        assert f"<b>Fig. S3. Title.</b> (<b>A</b>) {prose}" in view.page()


def test_renamed_figures_keep_their_drawings(folder: Path) -> None:
    pages = Assembly(folder, folder.parent / "captions.md", "science").pages()

    assert [(figure.name, figure.title) for figure in pages.figures] == [
        ("extended-data-2.svg", "Fig. S2"),
        ("figure-2.svg", "Fig. 2"),
    ]


def test_saving_renamed_captions_never_replaces_a_file(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("finalfigure.figureserver.serve", lambda *args, **kwargs: None)
    captions, new = folder.parent / "captions.md", folder.parent / "science.md"
    before = captions.read_bytes()
    command = ["assemble", str(folder), "--captions", str(captions), "--journal", "science", "--save-captions"]

    assert main([*command, str(new)]) == 0
    assert "## Extended Data Fig. 2\n" in new.read_text(encoding="utf-8")
    assert main([*command, str(captions)]) == 1
    assert "File exists" in capsys.readouterr().err
    assert captions.read_bytes() == before


def test_single_letters_in_bold_or_italics_end_where_they_should() -> None:
    assert _caption_html("(**A**) One *P* (**B**).") == "(<b>A</b>) One <i>P</i> (<b>B</b>)."


def test_headings_and_captions_get_the_same_number(tmp_path: Path) -> None:
    for heading, own in (("Figure S", "Fig. S"), ("Supplementary Figure ", "Supplementary Fig. ")):
        text = (f"## Extended Data Figure 1\n\n**Extended Data Fig. 1 | Rest.** One.\n\n"
                f"## {heading}1\n\n**{own}1 | More.** Two.\n\n## {heading}2\n\nNo title.\n")
        for name in ("Extended Data Figure 1", f"{heading}1", f"{heading}2"):
            (tmp_path / f"{name}.svg").write_text("<svg/>")
        captions = tmp_path / "captions.md"
        for version in (text, rename_captions(text, "science")):  # as written, and saved and opened again
            captions.write_text(version)
            figures = {figure.title: figure.caption for figure in Assembly(tmp_path, captions, "science").pages().figures}
            assert [title.lower().replace("ure", ".") for title in figures] == ["fig. s1", "fig. s2", "fig. s3"]
            assert [re.findall(r"S\d", caption) for caption in figures.values()] == [["S1"], ["S2"], []]
        for svg in tmp_path.glob("*.svg"):
            svg.unlink()


def test_a_caption_that_opens_with_another_figure_keeps_its_heading(tmp_path: Path) -> None:
    captions = tmp_path / "captions.md"
    captions.write_text("## Figure 1\n\nMain result.\n\n## Figure 2\n\nFig. 1a repeated with a second cohort.\n")
    for name in ("Figure 1", "Figure 2"):
        (tmp_path / f"{name}.svg").write_text("<svg/>")
    for journal in ("nature", "science"):
        assert [figure.title for figure in Assembly(tmp_path, captions, journal).pages().figures] == ["Fig. 1", "Fig. 2"]


@pytest.mark.parametrize("opening", ["Extended Data Fig. 1a repeated", "**Extended Data Fig. 1** repeated"])
def test_a_supplementary_caption_can_open_with_an_extended_data_figure(tmp_path: Path, opening: str) -> None:
    captions = tmp_path / "captions.md"
    captions.write_text(f"## Extended Data Figure 1\n\nMore.\n\n## Supplementary Figure 1\n\n{opening} with a second cohort.\n\n"
                        "## Supplementary Figure 2\n\nOther.\n")
    for name in ("Extended Data Figure 1", "Supplementary Figure 1", "Supplementary Figure 2"):
        (tmp_path / f"{name}.svg").write_text("<svg/>")
    for journal, titles in (("nature", ["Extended Data Fig. 1", "Supplementary Fig. 1", "Supplementary Fig. 2"]),
                            ("science", ["Fig. S1", "Fig. S2", "Fig. S3"])):
        assert [figure.title for figure in Assembly(tmp_path, captions, journal).pages().figures] == titles
