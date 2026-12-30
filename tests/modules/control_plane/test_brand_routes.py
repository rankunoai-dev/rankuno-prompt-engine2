"""The brand performance route: the project's own prompts, filters, and no writes."""

from __future__ import annotations

import sqlite3

import pytest

from tests.modules.control_plane.test_visibility_routes import PROMPT, _seed, client

__all__ = ["client"]


def _url(project) -> str:
    return f"/api/projects/{project.id}/brand-performance"


def _track(store, db, project) -> None:
    """Put the seeded prompt on the project's list, under the id its answers carry."""
    store.import_prompts(project.id, "What is the best procurement software?")
    with sqlite3.connect(db.path) as conn:
        conn.execute(
            "UPDATE project_prompts SET prompt_id = ? WHERE project_id = ?", (PROMPT, project.id)
        )


def test_only_the_projects_own_prompts_are_counted(client, store, project, db) -> None:
    _seed(db)
    before = client.get(_url(project))
    assert before.status_code == 200, before.text
    assert before.json()["scope"]["answers"] == 0
    assert before.json()["scope"]["other_prompts"] == 1

    _track(store, db, project)
    body = client.get(_url(project)).json()
    assert body["scope"]["answers"] == 2
    ours = next(b for b in body["brands"] if b["owner"] == "client")
    assert (ours["named"]["hits"], ours["cited"]["hits"]) == (1, 1)


def test_filters_reach_the_view(client, store, project, db) -> None:
    _seed(db)
    _track(store, db, project)
    one = client.get(_url(project), params={"engine": "PERPLEXITY"}).json()
    assert one["scope"]["engines"] == ["PERPLEXITY"]
    none = client.get(_url(project), params={"topic": "Nope"}).json()
    assert none["scope"]["answers"] == 0
    neutral = client.get(_url(project), params={"names": "none"}).json()
    assert neutral["scope"]["answers"] == 2


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"period": "soon"}, 400),
        ({"names": "everyone"}, 422),
        ({"engine": "ALTAVISTA"}, 422),
        ({"limit": 0}, 422),
    ],
)
def test_bad_input_is_refused(client, project, db, params, status) -> None:
    _seed(db)
    assert client.get(_url(project), params=params).status_code == status


def test_an_unknown_project_is_not_found(client) -> None:
    assert client.get("/api/projects/nope/brand-performance").status_code == 404


def test_the_route_writes_nothing(client, project, db) -> None:
    _seed(db)
    with sqlite3.connect(db.path) as conn:
        before = list(conn.iterdump())
    assert client.get(_url(project)).status_code == 200
    with sqlite3.connect(db.path) as conn:
        assert list(conn.iterdump()) == before


# -- weeks, days and the trend (ADR 0040) -------------------------------------------


def test_a_week_or_a_span_of_days_selects_the_runs(client, store, project, db) -> None:
    _seed(db)  # one run, on Thursday 10 September 2026: ISO week 37
    _track(store, db, project)
    week = client.get(_url(project), params={"period": "2026-W37"}).json()
    assert (week["scope"]["period"], week["scope"]["answers"]) == ("2026-W37", 2)
    assert week["scope"]["available_weeks"] == ["2026-W37"]
    assert client.get(_url(project), params={"period": "2026-W36"}).json()["scope"]["answers"] == 0
    days = client.get(_url(project), params={"from": "2026-09-10", "to": "2026-09-10"}).json()
    assert (days["scope"]["period"], days["scope"]["answers"]) == ("2026-09-10..2026-09-10", 2)
    after = client.get(_url(project), params={"from": "2026-09-11"}).json()
    assert after["scope"]["answers"] == 0


def test_the_trend_gives_one_point_a_period(client, store, project, db) -> None:
    _seed(db)
    _track(store, db, project)
    weekly = client.get(_url(project) + "/trend")
    assert weekly.status_code == 200, weekly.text
    body = weekly.json()
    assert [(p["key"], p["answers"]) for p in body["points"]] == [("2026-W37", 2)]
    assert body["scope"]["grain"] == "week"
    ours = body["brands"][0]
    assert (ours["owner"], ours["points"][0]["named"]["hits"]) == ("client", 1)
    monthly = client.get(_url(project) + "/trend", params={"grain": "month"}).json()
    assert [p["key"] for p in monthly["points"]] == ["2026-09"]
    one = client.get(_url(project) + "/trend", params={"engine": "PERPLEXITY", "matched": True})
    assert one.json()["scope"] | {"topics": []} == {
        "lob": one.json()["scope"]["lob"],
        "brand": "GEP",
        "grain": "week",
        "matched": True,
        "engines": ["PERPLEXITY"],
        "topics": [],
        "answers": 1,
        "prompts": 1,
        "unreadable_answers": 0,
    }


@pytest.mark.parametrize(
    ("path", "params", "status"),
    [
        ("", {"period": "2026-W99"}, 400),
        ("", {"from": "2026-09-12", "to": "2026-09-01"}, 400),
        ("", {"from": "yesterday"}, 422),
        ("/trend", {"grain": "day"}, 422),
        ("/trend", {"from": "2026-09-12", "to": "2026-09-01"}, 400),
        ("/trend", {"points": 0}, 422),
        ("/trend", {"points": 105}, 422),
        ("/trend", {"names": "everyone"}, 422),
    ],
)
def test_bad_periods_are_refused(client, project, db, path, params, status) -> None:
    _seed(db)
    assert client.get(_url(project) + path, params=params).status_code == status


def test_the_trend_of_an_unknown_project_is_not_found(client) -> None:
    assert client.get("/api/projects/nope/brand-performance/trend").status_code == 404


def test_the_trend_writes_nothing(client, store, project, db) -> None:
    _seed(db)
    _track(store, db, project)
    with sqlite3.connect(db.path) as conn:
        before = list(conn.iterdump())
    assert client.get(_url(project) + "/trend", params={"matched": True}).status_code == 200
    with sqlite3.connect(db.path) as conn:
        assert list(conn.iterdump()) == before
