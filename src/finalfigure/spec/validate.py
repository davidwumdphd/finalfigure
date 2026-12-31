"""The error for a bad setting, whether an author wrote it or a saved file holds it."""

import json
from collections.abc import Iterable

type JsonPath = tuple[str | int, ...]


def format_path(path: JsonPath) -> str:
    out = ""
    for part in path:
        if isinstance(part, int):
            out += f"[{part}]"
        elif part.isidentifier():
            out += f".{part}"
        else:
            out += f"[{json.dumps(part)}]"
    return out


class SpecValueError(ValueError):
    """A setting has an invalid value. ``path`` says where, inside a saved file."""

    def __init__(self, detail: str, path: JsonPath = ()) -> None:
        self.detail = detail
        self.path = path
        super().__init__(f"{format_path(path).lstrip('.')}: {detail}" if path else detail)

    def under(self, parent: JsonPath) -> "SpecValueError":
        return SpecValueError(self.detail, (*parent, *self.path))


def check_names(names: Iterable[str], where: str) -> None:
    """Reject group names that look alike because only the spaces around them differ, or that show nothing."""
    seen: dict[str, str] = {}
    for name in names:
        if name.isspace():
            raise SpecValueError(f"{where} a group name of only spaces; name it or leave it empty")
        if (same := seen.setdefault(name.strip(), name)) != name:
            raise SpecValueError(f"{where} the groups {same!r} and {name!r}, which differ only by spaces; "
                                 "make them the same in the data")
