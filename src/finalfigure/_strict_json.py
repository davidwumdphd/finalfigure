"""One JSON reader for every hand-editable file.

Python's reader keeps the last of two equal keys and accepts NaN. Either would lose
saved work silently on the next write.
"""

import json
import math


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-standard JSON constant {value!r}")


def finite_number(value: object, name: str) -> float:
    """A value from a hand-editable file or the browser, as a finite float."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            number = float(value)
        except OverflowError:
            number = math.inf
        if math.isfinite(number):
            return number
    raise ValueError(f"{name} must be a finite number")


def _finite_float(value: str) -> float:
    out = float(value)
    if not math.isfinite(out):
        raise ValueError(f"JSON number {value!r} is outside finite binary64 range")
    return out


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def strict_json(text: str | bytes) -> object:
    return json.loads(
        text,
        object_pairs_hook=_unique_object,
        parse_constant=_reject_constant,
        parse_float=_finite_float,
    )
