"""The table a layer draws from: typed columns, one row per mark, and a stable key per row."""

import csv
import hashlib
import io
import math
import stat
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Self

from finalfigure.spec.datasource import InlineData, RefData, _resolve_under_root
from finalfigure.spec.validate import SpecValueError, check_names
from finalfigure.stats import duration, merged


@dataclass(frozen=True)
class Column:
    name: str
    dtype: str
    values: tuple[object, ...]
    levels: tuple[str, ...] = ()  # the author's group order, when the data has one
    read: tuple[float, ...] = ()  # the numbers as they were read, when ``values`` merged some
    fault: str = ""  # why its names cannot be told apart; an error once the column is used

    def in_order(self, labels: Iterable[str]) -> tuple[str, ...]:
        """Distinct ``labels`` in the author's order, else numbers by size and text by letter."""
        found = set(labels)
        if found <= set(self.levels):
            return tuple(level for level in self.levels if level in found)
        if self.dtype in ("f64", "i64"):
            return tuple(sorted(found, key=lambda label: (float(label), label)))
        return tuple(sorted(found))


@dataclass(frozen=True)
class Table:
    columns: tuple[Column, ...]
    keys: tuple[object, ...]  # str per row after with_keys; None placeholders before
    n: int

    @classmethod
    def of(cls, columns: Iterable[Column], n: int) -> Self:
        return cls(tuple(columns), (None,) * n, n)

    @classmethod
    def from_rows(cls, dtypes: dict[str, str], rows: Iterable[tuple], levels: dict[str, tuple[str, ...]] = {}) -> Self:
        rows = list(rows)
        return cls.of((Column(name, dtype, tuple(row[i] for row in rows), levels.get(name, ()))
                       for i, (name, dtype) in enumerate(dtypes.items())), len(rows))

    def column(self, name: str, *, printed: bool = False) -> Column:
        """The column called ``name``. One that is only ``printed`` may hold any text."""
        for c in self.columns:
            if c.name == name:
                if c.fault and not printed:
                    raise SpecValueError(c.fault)
                return c
        raise ValueError(f"no column {name!r}; have {[c.name for c in self.columns]}")

    def numbers(self, name: str, reader: str) -> list[float]:
        """The column as finite floats without a negative zero. ``reader`` names what
        needs it in errors."""
        column = self.column(name)
        if column.dtype not in ("f64", "i64"):
            raise ValueError(f"{reader} field {name!r} must be numeric (f64/i64), got dtype {column.dtype!r}")
        numbers = []
        for value in column.values:
            try:
                number = float(value) + 0.0  # type: ignore[arg-type]
            except (OverflowError, TypeError, ValueError):
                number = math.nan
            if not math.isfinite(number):
                raise ValueError(f"column {name!r} has non-finite value {value!r}")
            numbers.append(number)
        return numbers

    def durations(self, name: str, reader: str) -> list[float]:
        """The column as follow-up times, from the numbers as they were read."""
        read = self.column(name).read
        return [duration(time) for time in read or self.numbers(name, reader)]

    def labels(self, name: str) -> tuple[str, ...]:
        """The column as row keys, which must not repeat."""
        labels = tuple(str(value) for value in self.column(name).values)
        seen: set[str] = set()
        for label in labels:
            if label in seen:
                raise ValueError(
                    f"duplicate stable key {label!r} from key field {name!r}; keys must be unique per row.")
            seen.add(label)
        return labels


def with_keys(table: Table, key_field: str | None) -> Table:
    """Key each row by ``key_field``, or by its position without one."""
    keys = tuple(map(str, range(table.n))) if key_field is None else table.labels(key_field)
    return replace(table, keys=keys)


def build_layer_table(data_source: object, key_field: str | None, root: Path) -> Table:
    return with_keys(materialize(data_source, root), key_field)


def materialize(source: object, root: Path) -> Table:
    """The data, with numbers that only rounding sets apart as one number. Groups, ties and
    times are then found by equality."""
    table = _read(source, root)
    return replace(table, columns=tuple(map(_merge, table.columns)))


def _merge(column: Column) -> Column:
    if column.dtype == "str":
        try:
            check_names(sorted(set(column.values)), f"column {column.name!r} has")
        except SpecValueError as error:
            return replace(column, fault=str(error))
    if column.dtype != "f64" or column.levels:
        return column
    numbers = {value: number for value, number in merged(column.values).items() if value != number}
    if not numbers:
        return column
    return replace(column, values=tuple(numbers.get(value, value) for value in column.values), read=column.values)


def _read(source: object, root: Path) -> Table:
    if isinstance(source, InlineData):
        n = len(next(iter(source.columns.values()), ()))
        return Table.of((Column(name, source.dtypes[name], tuple(values), source.levels.get(name, ()))
                         for name, values in source.columns.items()), n)
    if isinstance(source, RefData):
        return load_ref(source, root)
    raise TypeError(f"unknown data source: {type(source).__name__}")


class HashMismatchError(Exception):
    """A data file no longer has the contents the figure was made from."""


_PARSERS = {"str": str, "f64": float, "i64": int}


def load_ref(ref: RefData, root: Path) -> Table:
    """The CSV file ``ref`` names, after checking that its bytes have not changed."""
    if ref.format != "csv":
        raise ValueError(f"unsupported RefData format {ref.format!r}")
    path = _resolve_under_root(root, ref.path, label="RefData")
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        raise FileNotFoundError(f"RefData file not found: {path}") from None
    if not stat.S_ISREG(mode):
        raise ValueError(f"RefData path must name a regular file, got {path}")
    raw = path.read_bytes()
    actual = hashlib.sha256(raw).hexdigest()
    if actual != ref.sha256:
        raise HashMismatchError(
            f"RefData {ref.path!r}: declared sha256 {ref.sha256} != actual {actual}. "
            f"The committed file changed; re-author the figure or update the hash."
        )
    where = f"RefData {ref.path!r} CSV"
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    try:
        header, *rows = list(reader) or [[]]
    except csv.Error as exc:
        raise ValueError(f"{where} line {reader.line_num}: {exc}") from exc
    if not header:
        raise ValueError(f"{where} header: expected at least one named column.")
    for number, name in enumerate(header, start=1):
        if not name.strip():
            raise ValueError(f"{where} header: column {number} has an empty name.")
        if name in header[:number - 1]:
            raise ValueError(
                f"{where} header: duplicate column name {name!r} at columns {header.index(name) + 1} and {number}.")
    absent = sorted(set(ref.dtypes) - set(header))
    if absent:
        raise ValueError(f"{where} header: dtype declarations name absent columns: {', '.join(map(repr, absent))}.")
    for number, row in enumerate(rows, start=2):
        if len(row) != len(header):
            raise ValueError(
                f"{where} row {number}: expected {len(header)} fields from header, got {len(row)}.")

    columns = []
    for i, name in enumerate(header):
        dtype = ref.dtypes.get(name, "str")
        if dtype not in _PARSERS:
            raise ValueError(f"column {name!r} has unsupported declared dtype {dtype!r}")
        values = []
        for number, row in enumerate(rows, start=2):
            try:
                values.append(_PARSERS[dtype](row[i]))
            except ValueError as exc:
                raise ValueError(f"{where} row {number}, column {name!r}: {exc}") from None
        columns.append(Column(name, dtype, tuple(values)))
    return Table.of(columns, len(rows))
