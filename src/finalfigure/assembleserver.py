"""``finalfigure assemble``: each figure on a manuscript page with its caption.

Every page is US Letter with 1 inch margins. A figure keeps its printed size and shrinks
only when it is wider than the text. The folder and captions are read again on every
request, so a reload shows rebuilt figures and edited captions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from html import escape
from itertools import dropwhile
from pathlib import Path
from urllib.parse import quote

from finalfigure.figureserver import (
    RequestError,
    facts,
    file_url,
    html_page,
    natural,
    read_inside,
    require_folder,
    svg_names,
)
from finalfigure.journals import NOTES, PANEL_HEADING, labeled_captions


@dataclass(frozen=True)
class Figure:
    """One SVG, the heading over it, and its caption in Markdown."""

    name: str
    title: str
    caption: str = ""


@dataclass(frozen=True)
class Pages:
    """The figures to show, and what the captions file and folder do not share."""

    figures: list[Figure]
    no_caption: list[str]
    no_figure: list[str]


def _key(name: str) -> str:
    """Reduce a heading or filename to what identifies the figure.

    "Extended Data Fig. 4" and "extended-data-4" are the same figure. "Figure 1.2" and
    "figure-12" are not, so a break between two digits stays.
    """
    name = re.sub(r"(?<=\d)[\W_]+(?=\d)", "-", name.casefold())
    return re.sub(r"(?<![a-z])fig(ure)?(?![a-z])|(?!(?<=\d)-\d)[\W_]", "", name)


def read_captions(text: str) -> dict[str, str]:
    """Captions by heading, without the notes above them. Each ``## `` heading names a figure."""
    captions: dict[str, str] = {}
    for section in re.split(r"^## ", text.removeprefix("\ufeff"), flags=re.MULTILINE)[1:]:
        heading, _, body = section.partition("\n")
        heading = heading.strip()
        if _key(heading) in map(_key, captions):
            raise ValueError(f"two captions are for {heading!r}")
        lines = [line.strip() for line in body.splitlines() if line.strip()]
        shown = dropwhile(lambda line: line.startswith(NOTES), lines)
        captions[heading] = " ".join(line[4:] if PANEL_HEADING.match(line) else line for line in shown)
    return captions


def pair_captions(names: set[str], captions: dict[str, str]) -> Pages:
    """Match captions to SVGs, in the order of the captions."""
    wanted = {_key(heading) for heading in captions}
    matched: dict[str, str] = {}
    for name in sorted(names, key=natural):
        key = _key(Path(name).stem)
        if key not in wanted:
            continue
        if key in matched:
            raise ValueError(f"{matched[key]} and {name} both match one caption heading")
        matched[key] = name
    return Pages(
        figures=[
            Figure(matched[_key(heading)], heading, caption)
            for heading, caption in captions.items()
            if _key(heading) in matched
        ],
        no_caption=sorted(names - set(matched.values()), key=natural),
        no_figure=[heading for heading in captions if _key(heading) not in matched],
    )


@dataclass(frozen=True)
class Assembly:
    """A folder of SVGs and, optionally, their captions."""

    folder: Path
    captions: Path | None = None
    journal: str | None = None

    def __post_init__(self) -> None:
        require_folder(self.folder)

    def pages(self) -> Pages:
        names = svg_names(self.folder)
        if self.captions is None:
            ordered = sorted(names, key=natural)
            return Pages([Figure(name, Path(name).stem) for name in ordered], [], [])
        text = self.captions.read_text(encoding="utf-8")
        if self.journal is None:
            return pair_captions(names, read_captions(text))
        text, labels = labeled_captions(text, self.journal)
        pages = pair_captions(names, read_captions(text))
        return replace(pages, figures=[
            replace(figure, title=labels.get(figure.title, figure.title)) for figure in pages.figures])

    def summary(self) -> str:
        pages = self.pages()
        text = f"{len(pages.figures)} figures"
        if self.captions is not None:
            text += f", without a caption: {len(pages.no_caption)}"
            text += f", captions without a figure: {len(pages.no_figure)}"
        return text

    def _formats(self, name: str) -> list[str]:
        """The figure's SVG, and its PNG and PDF where they exist."""
        others = [Path(name).stem + suffix for suffix in (".png", ".pdf")]
        return [name, *(other for other in others if (self.folder / other).is_file())]

    def figure(self, group: str, name: str) -> bytes:
        shown = {file for figure in self.pages().figures for file in self._formats(figure.name)}
        if group != "figures" or name not in shown:
            raise RequestError(f"no figure at /{group}/{name}", status=404)
        return read_inside(self.folder, name)

    def page(self) -> str:
        pages = self.pages()
        rows = [("Figures", str(self.folder))]
        if self.captions is not None:
            rows.append(("Captions", str(self.captions)))
            if self.journal is None:
                rows.append(("Numbering", "Use --journal nature or --journal science to fill in figure and panel labels before printing."))
        header = facts(rows, [("No caption", pages.no_caption), ("No figure", pages.no_figure)])
        sections = "".join(_section(figure, self._formats(figure.name)) for figure in pages.figures)
        links = "".join(
            f'<a href="#{quote(figure.name)}">{escape(figure.title)}</a>\n'
            for figure in pages.figures
        )
        return html_page(
            "Assembled",
            "assemble",
            nav=links,
            main=f"<header>\n<h1>Assembled</h1>\n{header}</header>\n"
            + (
                f'{_TOOLBAR}<div class="pages">\n{sections}</div>\n'
                if sections
                else "<p>No figures to show.</p>\n"
            ),
        )


_TOOLBAR = """<div class="toolbar">
<div class="segments" role="group" aria-label="Page layout">
<button type="button" data-layout="continuous" aria-pressed="true">Continuous</button>
<button type="button" data-layout="side" aria-pressed="false">Side by side</button>
</div>
<div class="segments" role="group" aria-label="Page scale">
<button type="button" data-scale="fit" aria-pressed="false">Fit</button>
<button type="button" data-scale="full" aria-pressed="true">100%</button>
</div>
</div>
"""


def _caption_html(caption: str) -> str:
    """Caption text with ``**bold**``, ``*italic*`` and backslash escapes. As in Markdown, stars
    that no others close stay, so "*P < 0.05, **P < 0.01" and "HLA-A*02:01" keep theirs."""
    text = re.sub(r"\\([\\*_])", lambda match: f"&#{ord(match[1])};", escape(caption))
    parts = re.split(r"(\*+)", text)  # text, stars, text, and so on
    stars = {n: len(parts[n]) for n in range(1, len(parts), 2)}
    starts, ends = dict.fromkeys(stars, ""), dict.fromkeys(stars, "")
    opened: list[int] = []
    for n in stars:
        before, after = parts[n - 1], parts[n + 1]
        while stars[n] and opened and re.search(r"[^\s(\[]\Z", before) and not re.match(r"\w", after):
            start = opened[-1]  # as in "**P*", a star and an italic P, or "**b *c***"
            if stars[n] == 2 or stars[n] == 3 != sum(stars[at] for at in opened[-2:]):
                start = next((at for at in reversed(opened) if len(parts[at]) == stars[n]), start)
            count = min(stars[start], stars[n], 2)
            tag = "ib"[count - 1]
            stars[start] -= count
            stars[n] -= count
            starts[start] = f"<{tag}>{starts[start]}"
            ends[n] += f"</{tag}>"
            del opened[opened.index(start) + bool(stars[start]):]
        if stars[n] and re.match(r"[^\s.,;:)\]]", after) and not re.search(r"\w\Z", before):
            opened.append(n)
    for n, left in stars.items():
        parts[n] = ends[n] + "*" * left + starts[n]
    return "".join(parts)


def _section(figure: Figure, formats: list[str]) -> str:
    title = escape(figure.title)
    downloads = "".join(
        f'<a download href="{file_url("figures", file)}" '
        f'aria-label="Download {title} {kind}">{kind}</a>\n'
        for file in formats
        for kind in [Path(file).suffix[1:].upper()]
    )
    return f"""<section id="{escape(figure.name)}">
<h2>{title}</h2><p class="downloads">{downloads}</p>
<p class="error" hidden></p>
<p class="overflow" hidden>Taller than the 9 inch text area.</p>
<div class="paper"><div class="margins">
<a class="figure" href="{file_url("figures", figure.name)}" target="_blank" rel="noopener" data-alt="{title}" aria-label="Open {title} at full size in a new tab"></a>
<p class="caption">{_caption_html(figure.caption)}</p>
</div></div>
<div class="paper" hidden><div class="margins"></div></div>
</section>
"""
