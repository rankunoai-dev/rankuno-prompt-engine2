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
