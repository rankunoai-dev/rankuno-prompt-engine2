"""Weeks, months and spans of days for the brand pages (ADR 0040)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from src.core.sqlite import connect
from src.modules.brand.periods import bucket_bounds, bucket_of, buckets_between, resolve_period
from tests.modules.reporting.test_visibility import CLIENT, RUN_B, RUN_C, RUN_NOV, seed

LOB = CLIENT.lob


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(seed(tmp_path / "p.sqlite").path)
    yield connection
    connection.close()


def ids(runs: list[tuple[str, datetime]]) -> list[str]:
    return [run_id for run_id, _ in runs]


def test_a_moment_falls_in_one_week_and_one_month() -> None:
    at = datetime(2026, 12, 18, 9, tzinfo=UTC)
    assert (bucket_of(at, "week"), bucket_of(at, "month")) == ("2026-W51", "2026-12")


def test_new_years_day_can_belong_to_the_old_years_last_week() -> None:
    at = datetime(2027, 1, 1, 12, tzinfo=UTC)
    assert (bucket_of(at, "week"), bucket_of(at, "month")) == ("2026-W53", "2027-01")


def test_a_period_is_taken_in_utc() -> None:
    late_sunday = datetime(2026, 12, 20, 23, 30, tzinfo=timezone(timedelta(hours=-5)))
    assert bucket_of(late_sunday, "week") == "2026-W52"


def test_a_week_runs_monday_to_sunday_and_a_month_to_its_last_day() -> None:
    assert bucket_bounds("2026-W51") == (date(2026, 12, 14), date(2026, 12, 20))
    assert bucket_bounds("2026-12") == (date(2026, 12, 1), date(2026, 12, 31))
    assert bucket_bounds("2026-02") == (date(2026, 2, 1), date(2026, 2, 28))


def test_every_period_between_two_is_listed_across_a_year_end() -> None:
    assert buckets_between("2026-W52", "2027-W01", "week") == ["2026-W52", "2026-W53", "2027-W01"]
    assert buckets_between("2026-11", "2027-02", "month") == [
        "2026-11",
        "2026-12",
        "2027-01",
        "2027-02",
    ]
    assert buckets_between("2026-12", "2026-12", "month") == ["2026-12"]


def test_a_week_selects_the_runs_that_started_in_it(conn: sqlite3.Connection) -> None:
    runs, name, months, weeks = resolve_period(conn, LOB, "2026-w51")
    assert (ids(runs), name) == ([RUN_C], "2026-W51")
    assert months == ["2026-12", "2026-11"]
    assert weeks == ["2026-W51", "2026-W49", "2026-W47"]


def test_a_week_with_no_run_is_empty_not_an_error(conn: sqlite3.Connection) -> None:
    runs, name, _, _ = resolve_period(conn, LOB, "2026-W50")
    assert (runs, name) == ([], "2026-W50")


def test_month_latest_and_all_mean_what_they_mean_on_visibility(conn: sqlite3.Connection) -> None:
    assert ids(resolve_period(conn, LOB, "2026-11")[0]) == [RUN_NOV]
    assert ids(resolve_period(conn, LOB, None)[0]) == [RUN_B, RUN_C]
    assert resolve_period(conn, LOB, "latest")[1] == "2026-12"
    assert ids(resolve_period(conn, LOB, "all")[0]) == [RUN_NOV, RUN_B, RUN_C]


def test_days_win_over_the_period_and_include_both_ends(conn: sqlite3.Connection) -> None:
    runs, name, _, _ = resolve_period(conn, LOB, "2026-11", date(2026, 12, 5), date(2026, 12, 5))
    assert (ids(runs), name) == ([RUN_B], "2026-12-05..2026-12-05")
    assert ids(resolve_period(conn, LOB, None, date(2026, 12, 1), None)[0]) == [RUN_B, RUN_C]
    assert ids(resolve_period(conn, LOB, None, None, date(2026, 12, 4))[0]) == [RUN_NOV]


@pytest.mark.parametrize(
    ("period", "message"),
    [
        ("soon", "period must be"),
        ("2026-13", "period must be"),
        ("2025-W53", "there is no week 2025-W53"),
        ("2026-W00", "there is no week 2026-W00"),
        ("9999-W52", "there is no week 9999-W52"),
    ],
)
def test_a_period_that_is_not_one_is_refused(
    conn: sqlite3.Connection, period: str, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        resolve_period(conn, LOB, period)


def test_the_last_day_a_date_can_hold_reads_to_the_newest_run(conn: sqlite3.Connection) -> None:
    """A date field accepts 9999-12-31; it has no day after it, and is no error."""
    runs, name, _, _ = resolve_period(conn, LOB, None, date(2026, 12, 1), date.max)
    assert (ids(runs), name) == ([RUN_B, RUN_C], "2026-12-01..9999-12-31")
    assert ids(resolve_period(conn, LOB, None, None, date.max)[0]) == [RUN_NOV, RUN_B, RUN_C]


def test_a_week_that_ends_after_the_last_day_is_not_a_week() -> None:
    with pytest.raises(ValueError, match="ends after the last day"):
        bucket_bounds("9999-W52")
    assert bucket_bounds("9999-W51") == (date(9999, 12, 20), date(9999, 12, 26))


def test_days_out_of_order_are_refused(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValueError, match="is after"):
        resolve_period(conn, LOB, None, date(2026, 12, 9), date(2026, 12, 1))
