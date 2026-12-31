"""Dates as day numbers, and the dates an axis marks."""

import math
from collections.abc import Iterator
from datetime import datetime, timedelta

_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()  # strftime follows the locale
_MOST_TICKS = 7
_DAY = timedelta(days=1)


def day_number(value: object) -> float:
    """Days since the start of year 1, with the time of day as a fraction."""
    try:
        at = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"expected a date like '2024-01-31', got {value!r}") from exc
    if at.tzinfo is not None:
        raise ValueError(f"{value!r} has a time zone; convert the column to one local time without a zone")
    return at.toordinal() + (at - datetime.fromordinal(at.toordinal())) / _DAY


def day_text(number: float) -> str:
    """The date and time of a day number, as ISO text."""
    whole = math.floor(number)
    return (datetime.fromordinal(whole) + (number - whole) * _DAY).isoformat()


def date_ticks(low: float, high: float, *, hours: bool) -> Iterator[tuple[list[str], list[str]]]:
    """Sets of round dates between two day numbers with their labels, finest first. ``hours``
    allows times of day."""
    steps = [*((_timed, n) for n in (5, 15, 30, 60, 180, 360, 720) if hours), *((_daily, n) for n in (1, 2, 7, 14)),
             *((_monthly, n) for n in (1, 2, 3, 6)), *((_monthly, 12 * n) for n in (1, 2, 5, 10, 20, 50, 100))]
    months = len(_monthly(low, high, 1))
    for step, count in steps:
        if step is not _monthly and high - low > 400:
            continue
        if step is _daily and count == 14 and months >= 3:
            continue
        found = step(low, high, count)
        if 2 <= len(found) <= _MOST_TICKS:
            yield [at.isoformat() if at.hour or at.minute else at.date().isoformat() for at in found], _labels(found, step, count)


def _timed(low: float, high: float, count: int) -> list[datetime]:
    """Every ``count`` minutes."""
    first, last = math.ceil(low * 1440 / count - 1e-6), math.floor(high * 1440 / count + 1e-6)
    return [datetime.fromordinal(i * count // 1440) + timedelta(minutes=i * count % 1440) for i in range(first, last + 1)]


def _daily(low: float, high: float, count: int) -> list[datetime]:
    # Day 1 is a Monday, so weeks start on Mondays.
    first, last = math.ceil((low - 1) / count - 1e-9), math.floor((high - 1) / count + 1e-9)
    return [datetime.fromordinal(1 + i * count) for i in range(first, last + 1)]


def _monthly(low: float, high: float, count: int) -> list[datetime]:
    start, end = datetime.fromordinal(math.floor(low)), datetime.fromordinal(math.floor(high))
    first, last = start.year * 12 + start.month - 1, end.year * 12 + end.month - 1
    dates = [datetime(i // 12, i % 12 + 1, 1) for i in range(-(-first // count) * count, last + 1, count) if i >= 12]
    return [at for at in dates if low - 1e-6 <= at.toordinal() <= high + 1e-6]


def _labels(dates: list[datetime], step: object, count: int) -> list[str]:
    if step is _timed:
        return [f"{at:%H:%M}" if at.hour or at.minute else f"{_MONTHS[at.month - 1]} {at.day}" for at in dates]
    if step is _daily:
        return [f"{_MONTHS[at.month - 1]} {at.day}" for at in dates]
    if count % 12 == 0:
        return [str(at.year) for at in dates]
    one_year = len({at.year for at in dates}) == 1
    return [_MONTHS[at.month - 1] + ("" if one_year else f" {at.year}") for at in dates]
