"""``finalfigure compare``: old and new figures side by side in the browser.

SVGs in two folders are matched by filename. The browser draws each pair and finds what
differs, so the check needs no image library. Both folders are listed again on every
request, so a reload shows rebuilt figures.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html import escape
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


_EXTRA = re.compile(r"(?<![a-z])(extended|supp(l[a-z]*)?(?![a-z])|ed[\W_]*\d|s\d)")
_PANEL = re.compile(r"(.*\d)[\W_]*([a-z])")


def outline(names: set[str]) -> dict[str, dict[str, str]]:
    """Each figure with its panels by letter. Main figures come before extended and supplementary ones.

    "figure-3a" is a panel only if "figure-3" is there too.
    """
    stems = {name: Path(name).stem.casefold() for name in names}
    whole = {stem: name for name, stem in stems.items()}
    ordered = sorted(names, key=lambda name: (bool(_EXTRA.search(stems[name])), natural(stems[name]), name))
    panels = {name: (whole[found[1]], found[2]) for name in ordered
              if (found := _PANEL.fullmatch(stems[name])) and found[1] in whole}
    figures: dict[str, dict[str, str]] = {name: {} for name in ordered if name not in panels}
    for name, (figure, letter) in sorted(panels.items(), key=lambda item: item[1][1]):
        figures[figure][name] = letter
    return figures


@dataclass(frozen=True)
class Matches:
    """SVG filenames in both folders, in the order shown, and in only one."""

    both: list[str]
    only_old: list[str]
    only_new: list[str]


def match_figures(old: Path, new: Path) -> Matches:
    before, after = svg_names(old), svg_names(new)
    return Matches(
        both=[name for figure, panels in outline(before & after).items() for name in (figure, *panels)],
        only_old=sorted(before - after, key=natural),
        only_new=sorted(after - before, key=natural),
    )


@dataclass(frozen=True)
class Comparison:
    """The two folders being compared."""

    old: Path
    new: Path

    def __post_init__(self) -> None:
        require_folder(self.old)
        require_folder(self.new)

    def matches(self) -> Matches:
        return match_figures(self.old, self.new)

    def summary(self) -> str:
        matches = self.matches()
        return (
            f"{len(matches.both)} matched, {len(matches.only_old)} only in old, "
            f"{len(matches.only_new)} only in new"
        )

    def figure(self, group: str, name: str) -> bytes:
        folder = {"old": self.old, "new": self.new}.get(group)
        if folder is None or name not in self.matches().both:
            raise RequestError(f"no matched figure at /{group}/{name}", status=404)
        return read_inside(folder, name)

    def page(self) -> str:
        matches = self.matches()
        header = facts(
            [("Old", str(self.old)), ("New", str(self.new))],
            [("Only in old", matches.only_old), ("Only in new", matches.only_new)],
        )
        figures = "".join(map(_figure, matches.both))
        return html_page(
            "Comparison",
            "compare",
            nav=_SWITCH + "".join(_links(*item) for item in outline(set(matches.both)).items()),
            main=f"<header>\n<h1>Comparison</h1>\n{header}</header>\n"
            + (figures or "<p>No SVG filename is in both folders.</p>\n"),
        )


_SWITCH = (
    '<button type="button" class="switch" role="switch" aria-checked="false" '
    'aria-keyshortcuts="Space" title="Space bar">Highlight Changes<span aria-hidden="true"></span></button>\n'
)


def _links(figure: str, panels: dict[str, str]) -> str:
    title = Path(figure).stem
    nested = "".join(_link(name, letter) for name, letter in panels.items())
    group = f'<div class="panels" role="group" aria-label="{escape(title)} panels">\n{nested}</div>\n'
    return _link(figure, title) + (group if panels else "")


def _link(name: str, label: str) -> str:
    return (
        f'<a href="#{quote(name)}">{escape(label)}'
        '<span class="dot" role="img" aria-label="Checking" title="Checking"></span></a>\n'
    )


def _figure(name: str) -> str:
    title = escape(Path(name).stem)
    sides = "".join(
        f'<div><h3>{side.title()}</h3><a class="sheet" href="{file_url(side, name)}" '
        f'target="_blank" rel="noopener" data-alt="{side.title()} {title}" '
        f'aria-label="Open {side} {title} at full size in a new tab">'
        '<span class="boxes" aria-hidden="true"></span></a></div>\n'
        for side in ("old", "new")
    )
    return (
        f'<section id="{escape(name)}">\n<h2>{title}</h2><span class="status">Checking</span>\n'
        f'<p class="error" hidden></p>\n<div class="sides">\n{sides}</div>\n</section>\n'
    )
