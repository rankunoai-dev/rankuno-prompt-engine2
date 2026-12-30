"""Periods for the brand pages: a month, a week or a span of days (ADR 0040).

A run belongs to the period it *started* in, in UTC, so a run that crosses
midnight stays one point. Weeks are ISO weeks: Monday to Sunday, named
`2026-W51`, and the year is the ISO year, which differs from the calendar year
for a few days around New Year.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import UTC, date, datetime, timedelta
from typing import Final, Literal

from src.modules.reporting.visibility import _MAX_RUNS, _resolve_scope
from src.modules.reporting.workbook import resolve_runs

__all__ = ["Grain", "bucket_bounds", "bucket_of", "buckets_between", "resolve_period"]

Grain = Literal["week", "month"]
Runs = list[tuple[str, datetime]]

_WEEK: Final = re.compile(r"^(\d{4})-w(\d{2})$")
_FIRST: Final = datetime.min.replace(tzinfo=UTC)
_LAST: Final = datetime.max.replace(tzinfo=UTC)


def bucket_of(when: datetime, grain: Grain) -> str:
    """The week (`2026-W51`) or month (`2026-12`) a moment falls in, in UTC."""
    stamp = when.astimezone(UTC)
    if grain == "month":
        return stamp.strftime("%Y-%m")
    year, week, _ = stamp.isocalendar()
    return f"{year}-W{week:02d}"


def bucket_bounds(key: str) -> tuple[date, date]:
    """First and last day of a week or month.

    Raises:
        ValueError: the week does not exist (`2026-W54`, or week 53 of a 52-week
            year), or it ends after the last day a date can hold.
    """
    if "W" in key:
        first = date.fromisocalendar(int(key[:4]), int(key[6:]), 1)
        try:
            return first, first + timedelta(days=6)
        except OverflowError:
            msg = f"week {key} ends after the last day a date can hold"
            raise ValueError(msg) from None
    year, month = int(key[:4]), int(key[5:7])
    following = date(year + (month == 12), month % 12 + 1, 1)
    return date(year, month, 1), following - timedelta(days=1)


def buckets_between(first: str, last: str, grain: Grain) -> list[str]:
    """Every period from `first` to `last`, so one nobody ran in shows as a gap."""
    keys: list[str] = []
    day, end = bucket_bounds(first)[0], bucket_bounds(last)[0]
    while day <= end:
        keys.append(bucket_of(datetime(day.year, day.month, day.day, tzinfo=UTC), grain))
        day = bucket_bounds(keys[-1])[1] + timedelta(days=1)
    return keys


def _midnight(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def resolve_period(
    conn: sqlite3.Connection,
    lob: str,
    period: str | None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> tuple[Runs, str, list[str], list[str]]:
    """Runs of the period, the period's name, and the months and weeks on offer.

    Dates win over `period`. A week is `2026-W51`; `latest`, `all` and a month
    mean what they mean on the Visibility tab, whose parser reads them.

    Raises:
        ValueError: `period` is none of the accepted forms, the week does not
            exist, or `date_from` is after `date_to`.
    """
    every = [
        row
        for row in resolve_runs(conn, lob, date_from=_FIRST, date_to=_LAST, limit=_MAX_RUNS)
        if row[1].year > 1  # an unreadable stamp is read as year 1; it has no period
    ]
    weeks = sorted({bucket_of(started, "week") for _, started in every}, reverse=True)
    months = sorted({bucket_of(started, "month") for _, started in every}, reverse=True)
    if date_from or date_to:
        if date_from and date_to and date_from > date_to:
            msg = f"from ({date_from}) is after to ({date_to})"
            raise ValueError(msg)
        start = _midnight(date_from) if date_from else _FIRST
        end = _LAST
        # The last day a date can hold has no day after it: that one reads to the end.
        if date_to and date_to < date.max:
            end = _midnight(date_to) + timedelta(days=1)
        name = f"{date_from or ''}..{date_to or ''}"
        return [row for row in every if start <= row[1] < end], name, months, weeks
    week = _WEEK.match((period or "").strip().lower())
    if week:
        name = f"{week[1]}-W{week[2]}"
        try:
            first, last = bucket_bounds(name)
        except ValueError:
            msg = f"there is no week {name}"
            raise ValueError(msg) from None
        start, end = _midnight(first), _midnight(last) + timedelta(days=1)
        return [row for row in every if start <= row[1] < end], name, months, weeks
    try:
        runs, name, _ = _resolve_scope(conn, lob, period)
    except ValueError:
        msg = (
            "period must be 'latest', 'all', a month like 2026-12 or a week like 2026-W51; "
            f"got {period!r}"
        )
        raise ValueError(msg) from None
    return runs, name, months, weeks
