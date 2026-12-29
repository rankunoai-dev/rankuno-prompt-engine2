"""The server keeps one connection open so the stores' short-lived ones stay cheap."""

from __future__ import annotations

import threading

import pytest

from src.core.sqlite import connect
from src.modules.control_plane.__main__ import hold_open
from src.modules.prompt_tracking import time_series_db
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB


def test_the_wal_survives_other_connections_closing_and_writes_still_work(tmp_path):
    path = tmp_path / "t.sqlite"
    wal = tmp_path / "t.sqlite-wal"

    def write(sql: str) -> None:
        conn = connect(path)
        with conn:
            conn.execute(sql)
        conn.close()

    write("CREATE TABLE t (x INTEGER)")
    assert not wal.exists()

    held = hold_open(path)
    assert not held.in_transaction
    write("INSERT INTO t VALUES (1)")
    assert wal.exists()
    assert held.execute("SELECT x FROM t").fetchall() == [(1,)]

    held.close()
    assert not wal.exists()


def test_a_shared_block_opens_one_connection_and_sees_other_writers(tmp_path, monkeypatch):
    path = tmp_path / "t.sqlite"
    db = TimeSeriesDB(path)
    opened: list[object] = []

    def counting(target):
        conn = connect(target)
        opened.append(conn)
        return conn

    monkeypatch.setattr(time_series_db, "connect", counting)
    with db.shared(), db.shared():
        db.prompt_records(["a"])
        other = connect(path)
        with other:
            other.execute("CREATE TABLE seen_by_later_reads (x INTEGER)")
        other.close()
        with db._connect() as conn:
            assert conn.execute("SELECT count(*) FROM seen_by_later_reads").fetchall() == [(0,)]
        assert len(opened) == 1

        worker = threading.Thread(target=lambda: db.prompt_records(["a"]))
        worker.start()
        worker.join()
        assert len(opened) == 2, "another thread must not borrow this thread's connection"

    db.prompt_records(["a"])
    assert len(opened) == 3


def test_a_failure_inside_a_shared_block_rolls_back_and_releases(tmp_path):
    db = TimeSeriesDB(tmp_path / "t.sqlite")
    with pytest.raises(RuntimeError), db.shared(), db._connect() as conn:
        conn.execute("CREATE TABLE kept (x INTEGER)")
        conn.execute("INSERT INTO kept VALUES (1)")
        raise RuntimeError
    with db._connect() as conn:
        assert conn.execute("SELECT count(*) FROM kept").fetchall() == [(0,)]
