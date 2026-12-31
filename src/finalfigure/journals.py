"""Journal labels for figure headings, caption titles and panel lines."""

from __future__ import annotations

import re
from itertools import takewhile
from string import ascii_lowercase

JOURNALS = ("nature", "science")
NOTES = ("Changed:", "Published as:", "Pending:")

# The heading is also the key that pairs a caption with its drawing.
_HEADING = re.compile(
    r"(?:(?P<extended>Extended[ _-]*Data|ED)|(?P<supp>Supplement(?:ary|al)?))?[ _-]*"
    r"(?:Fig(?:ure|\.)?[ _-]*)?(?P<s>S?)(?P<number>\d+)(?P<panel>[a-z]?)", re.IGNORECASE,
)
# A plain title needs the explicit bar. A sentence opening with "Fig. 1" is prose.
_TITLE = re.compile(
    r"(?P<bold>\*\*)?(?:(?:Extended Data|Supplement(?:ary|al)?) )?Fig(?:ure|\.)"
    r"(?: S?\d+[a-z]?)?[ \t]*(?P<sep>[|.])(?=\s|\*\*|$)", re.IGNORECASE,
)
# Keep the heading in saved files. A line break alone never turns prose into a label.
PANEL_HEADING = re.compile(r"### (?:Panel|\*\*[a-z],\*\*|\(\*\*[A-Z]\*\*\))(?=[ \t]*\r?$)")


def _labels(headings: list[str], science: bool) -> dict[str, str]:
    figures = {name: match for name in headings if (match := _HEADING.fullmatch(name))}
    offset = max((int(m["number"]) for m in figures.values() if m["extended"]), default=0)
    labels = {}
    for name, match in figures.items():
        number, panel = int(match["number"]), match["panel"]
        extra = match["extended"] or match["s"] or match["supp"]
        prefix = "Fig. "
        if extra and science:
            prefix = "Fig. S"
            if not match["extended"]:
                number += offset
        elif extra:
            prefix = "Extended Data Fig. " if match["extended"] or not offset else "Supplementary Fig. "
        labels[name] = f"{prefix}{number}{panel.upper() if science else panel.lower()}"
    return labels


def _caption(body: str, label: str, science: bool) -> str:
    lines = body.splitlines(keepends=True)
    start = sum(1 for _ in takewhile(lambda line: not line.strip() or line.strip().startswith(NOTES), lines))
    if start == len(lines):
        return body
    title = _TITLE.match(lines[start])
    if title and (title["bold"] or title["sep"] == "|"):
        prefix = (title["bold"] or "") + label + ("." if science and title["bold"] else " |")
        lines[start] = prefix + lines[start][title.end():]

    position = 0
    for i in range(start, len(lines)):
        if panel := PANEL_HEADING.match(lines[i]):
            if position == len(ascii_lowercase):
                raise ValueError(f"{label} has more than 26 panel lines")
            letter = ascii_lowercase[position]
            marker = f"(**{letter.upper()}**)" if science else f"**{letter},**"
            lines[i] = "### " + marker + lines[i][panel.end():]
            position += 1
    return "".join(lines)


def labeled_captions(text: str, journal: str) -> tuple[str, dict[str, str]]:
    """Use the same labels for the saved captions and the assembly page."""
    if journal not in JOURNALS:
        raise ValueError(f"journal must be one of {', '.join(JOURNALS)}; got {journal!r}")
    science = journal == "science"
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    parts = re.split(r"(?m)^(## [^\r\n]*(?:\r?\n|$))", text[len(bom):])
    headings = [line[3:].strip() for line in parts[1::2]]
    labels = _labels(headings, science)
    for i, name in enumerate(headings, 1):
        if name in labels:
            parts[2 * i] = _caption(parts[2 * i], labels[name], science)
    return bom + "".join(parts), labels


def rename_captions(text: str, journal: str) -> str:
    """Format structural labels while preserving the Markdown keys and all author prose."""
    return labeled_captions(text, journal)[0]
