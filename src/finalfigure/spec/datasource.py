"""Where a figure's data comes from: columns saved in its spec, or a CSV file it names.

``RefData`` records the file's sha256, so a file that has changed is an error rather than
a different figure. Column types are declared, never guessed from the values.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from finalfigure.spec.properties import (
    Dict, Enum, Float, Int, List, Nullable, Property, Str, read_fields, read_kind,
)
from finalfigure.spec.validate import JsonPath, SpecValueError

_COLUMN_TYPES = {"f64": Nullable(Float()), "i64": Nullable(Int()), "str": Nullable(Str())}
_DTYPES = Dict(Enum(*_COLUMN_TYPES))


class DataSource:
    @classmethod
    def from_wire(cls, value: object, path: JsonPath = ()) -> "InlineData | RefData":
        kind, settings = read_kind({"inline": InlineData, "ref": RefData}, value, path)
        settings = read_fields(kind.wire_fields, settings, path)
        if kind is RefData:
            return RefData(**settings)
        for name, column in settings["columns"].items():
            dtype = settings["dtypes"].get(name)
            if dtype is not None:
                List(_COLUMN_TYPES[dtype]).read(column, (*path, "columns", name))
        try:
            return InlineData(**{
                name: {k: tuple(v) for k, v in item.items()} if name != "dtypes" else item
                for name, item in settings.items()
            })
        except SpecValueError as error:
            raise error.under(path) from None


@dataclass(frozen=True)
class InlineData(DataSource):
    columns: dict[str, tuple]
    dtypes: dict[str, str]
    # Columns of the author's table that no plot can draw, such as one with blanks or
    # dates: name -> why. Only a figure that names one of them has to stop.
    unusable: dict[str, str] = field(default_factory=dict)
    # The author's group order for a column, such as Placebo, Low, High.
    levels: dict[str, tuple[str, ...]] = field(default_factory=dict)

    wire_fields = {
        "columns": Dict(List(Property())), "dtypes": _DTYPES, "levels": Dict(List(Str()), default={}),
    }

    def __post_init__(self) -> None:
        if set(self.columns) != set(self.dtypes):
            odd = min(set(self.columns) ^ set(self.dtypes))
            raise SpecValueError(
                f"columns and dtypes must name the same columns; {odd!r} is in only one", ("dtypes",))
        lengths = {name: len(values) for name, values in self.columns.items()}
        if len(set(lengths.values())) > 1:
            detail = ", ".join(f"{name}={lengths[name]}" for name in sorted(lengths))
            raise SpecValueError(f"InlineData columns must have equal lengths; got {detail}")

    def to_wire(self) -> dict:
        out = {
            "kind": "inline",
            "columns": {k: list(v) for k, v in self.columns.items()},
            "dtypes": dict(self.dtypes),
        }
        if self.levels:
            out["levels"] = {k: list(v) for k, v in self.levels.items()}
        return out


@dataclass(frozen=True)
class RefData(DataSource):
    path: str
    sha256: str
    format: str
    dtypes: dict[str, str] = field(default_factory=dict)

    wire_fields = {"path": Str(), "sha256": Str(), "format": Enum("csv"), "dtypes": _DTYPES}

    def to_wire(self) -> dict:
        return {"kind": "ref", **{name: getattr(self, name) for name in self.wire_fields}}


def _resolve_under_root(root: Path, relative: str, *, label: str) -> Path:
    """Resolve one spec-owned resource without allowing root traversal."""
    if Path(relative).is_absolute():
        raise ValueError(f"{label} path must be relative to the resource root, got {relative!r}")
    return resource_under_root(relative, root, label=label)[1]


def resource_under_root(path: str | Path, root: str | Path | None, *, label: str) -> tuple[str, Path]:
    """A file an author names, as the relative path a spec saves and as a full path."""
    root_path = (Path.cwd() if root is None else Path(root)).resolve()
    file = (root_path / path).resolve()
    if not file.is_relative_to(root_path):
        raise ValueError(f"{label} path {str(path)!r} must stay within resource root {root_path}")
    # A relative path keeps the links it goes through.
    relative = file.relative_to(root_path) if Path(path).is_absolute() else Path(os.path.normpath(path))
    return relative.as_posix(), file
