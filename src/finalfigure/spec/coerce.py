"""Authoring-time data coercion into the engine's explicit InlineData form."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from numbers import Integral, Real

from finalfigure.spec.datasource import InlineData, RefData
from finalfigure.spec.validate import SpecValueError


class _UnusableColumn(SpecValueError):
    """The column's values cannot be drawn. A figure that does not use them still can."""


def _values(raw: object, name: str) -> tuple[object, ...]:
    if isinstance(raw, (str, bytes, bytearray)) or not hasattr(raw, "__iter__"):
        raise SpecValueError(f"data column {name!r} must be an iterable of values")
    if isinstance(raw, (set, frozenset)):
        raise SpecValueError(f"data column {name!r} is a set, which has no order; use a list")
    if isinstance(raw, Mapping):  # its keys are row numbers, as df.to_dict() writes them
        raise SpecValueError(f"data column {name!r} is a dictionary, not a list of values; pass the DataFrame "
                             "itself, or df.to_dict(orient='list')")
    values = tuple(raw)  # type: ignore[arg-type]
    if not values:
        raise SpecValueError(f"data column {name!r} is empty; dtype cannot be inferred")
    return values


def _typed(values: tuple[object, ...], name: str) -> tuple[tuple[object, ...], str]:
    if any(value is None or type(value).__name__ in ("NAType", "NaTType")
           or (isinstance(value, float) and math.isnan(value)) for value in values):
        raise _UnusableColumn(f"data column {name!r} contains missing values; drop or fill those rows")

    if all(isinstance(value, str) for value in values):
        return values, "str"
    if all(type(value).__name__ in ("bool", "bool_") for value in values):  # NumPy names its own bool_
        return tuple(str(value) for value in values), "str"
    if all(isinstance(value, Integral) and not isinstance(value, bool) for value in values):
        return tuple(int(value) for value in values), "i64"
    if all(isinstance(value, Real) and not isinstance(value, bool) for value in values):
        try:
            numeric = tuple(float(value) + 0.0 for value in values)  # without a negative zero
        except OverflowError:
            numeric = (math.inf,)
        if not all(math.isfinite(value) for value in numeric):
            raise _UnusableColumn(f"data column {name!r} contains a non-finite number")
        return numeric, "f64"
    # NumPy counts nanoseconds, which Python's dates cannot hold.
    dates = [value.astype("datetime64[us]").item() if type(value).__name__ == "datetime64" else value
             for value in values]
    if all(isinstance(value, date) for value in dates):
        if any(getattr(value, "tzinfo", None) for value in dates):
            raise _UnusableColumn(f"data column {name!r} has a time zone; convert it to one local time without a zone")
        texts = [value.isoformat() for value in dates]
        midnight = "T00:00:00"
        if all(text.endswith(midnight) or "T" not in text for text in texts):
            texts = [text.removesuffix(midnight) for text in texts]
        return tuple(texts), "str"
    found = ", ".join(sorted({type(value).__name__ for value in values}))
    raise _UnusableColumn(
        f"data column {name!r} holds {found}; a column needs all text, all numbers or all dates"
    )


def _category_order(dtype: object, used: set[str]) -> tuple[str, ...]:
    """The order a pandas categorical column gives the groups in ``used``. A filtered table keeps
    its removed groups, and their names are not stored."""
    categories = getattr(dtype, "categories", None)
    if not isinstance(categories, Iterable):
        return ()
    names = []
    for value in categories:
        try:
            (value,), _ = _typed((value,), "categories")
        except _UnusableColumn:
            pass
        # A column with times writes a date's midnight too.
        names.append(str(value) if str(value) in used else f"{value}T00:00:00")
    return tuple(name for name in names if name in used)


def _mapping(
    data: Mapping[object, object], column_types: Mapping[object, object] | None = None,
) -> InlineData:
    if not data:
        raise SpecValueError("data mapping must contain at least one column")

    columns: dict[str, tuple[object, ...]] = {}
    dtypes: dict[str, str] = {}
    unusable: dict[str, str] = {}
    levels: dict[str, tuple[str, ...]] = {}
    expected_n: int | None = None
    for raw_name, raw_values in data.items():
        if not isinstance(raw_name, str) or not raw_name:
            raise SpecValueError(f"data column names must be non-empty strings, got {raw_name!r}")
        values = _values(raw_values, raw_name)
        if expected_n is None:
            expected_n = len(values)
        elif len(values) != expected_n:
            raise SpecValueError(
                f"data columns have unequal lengths: {raw_name!r} has "
                f"{len(values)}, expected {expected_n}"
            )
        try:
            columns[raw_name], dtypes[raw_name] = _typed(values, raw_name)
        except _UnusableColumn as error:
            unusable[raw_name] = str(error)
            continue
        kind = column_types[raw_name] if column_types is not None else getattr(raw_values, "dtype", None)
        if order := _category_order(kind, {str(value) for value in columns[raw_name]}):
            levels[raw_name] = order
    return InlineData(columns=columns, dtypes=dtypes, unusable=unusable, levels=levels)


def _rows(data: Sequence[object]) -> InlineData:
    if not data:
        raise SpecValueError("row data must contain at least one row")
    first = data[0]
    if not isinstance(first, Mapping):
        raise SpecValueError(
            "sequence data must contain row mappings, such as "
            "[{'x': 1, 'y': 2}, ...]"
        )
    names = tuple(first)
    if not names:
        raise SpecValueError("row mappings must contain at least one column")
    expected = set(names)
    columns = {name: [] for name in names}
    for index, row in enumerate(data):
        if not isinstance(row, Mapping) or set(row) != expected:
            raise SpecValueError(
                f"row {index} has different columns; expected {list(names)!r}"
            )
        for name in names:
            columns[name].append(row[name])
    return _mapping(columns)


def coerce_data(data: object) -> InlineData | RefData | None:
    """Canonicalize common Python table shapes at authoring time.

    The resolver still receives only explicit ``InlineData`` or ``RefData`` and
    performs no dtype inference.
    """
    if data is None or isinstance(data, (InlineData, RefData)):
        return data
    names = getattr(data, "columns", None)
    to_dict = getattr(data, "to_dict", None)
    if names is not None and callable(to_dict):
        seen: set[str] = set()
        for name in names:
            if name in seen:
                raise SpecValueError(f"duplicate data column name {name!r}")
            seen.add(name)
        try:
            as_columns = to_dict(orient="list")
        except TypeError as exc:
            raise SpecValueError(
                f"could not convert {type(data).__name__} with to_dict(orient='list'); pass a dictionary "
                "of columns, which Polars makes with df.to_dict(as_series=False)"
            ) from exc
        if not isinstance(as_columns, Mapping):
            raise SpecValueError(
                f"{type(data).__name__}.to_dict(orient='list') must return a mapping"
            )
        return _mapping(as_columns, getattr(data, "dtypes", None))
    if isinstance(data, Mapping):
        return _mapping(data)
    if isinstance(data, Sequence) and not isinstance(data, (str, bytes, bytearray)):
        return _rows(data)
    raise SpecValueError(
        "data must be InlineData, RefData, a column mapping, row mappings, "
        f"or a DataFrame-like object; got {type(data).__name__}"
    )
