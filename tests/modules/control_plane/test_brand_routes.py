"""The brand performance routes: the project's own prompts, filters, and owner-only rulings."""

from __future__ import annotations

import sqlite3

import pytest

from src.integrations.schemas import Engine
from src.modules.brand.advice_store import AdviceStore
from src.modules.brand.schemas import AdviceCard, AdviceFact, BrandTheme, ThemePhrase
from src.modules.brand.theme_store import ThemeStore
from src.modules.prompt_tracking.schemas import MentionJudgement
from src.modules.prompt_tracking.sentiment import RUBRIC_VERSION, sentence_key
from tests.modules.control_plane.test_visibility_routes import AT, PROMPT, RUN, _seed, client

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


# -- themes (ADR 0041) ----------------------------------------------------------------


def _themed(store, db, project) -> ThemeStore:
    """Two scored sentences on the seeded answers, and two themes that hold their phrases."""
    _seed(db)
    _track(store, db, project)
    rows = [
        ("client", Engine.CHATGPT_SEARCH, "GEP SMART is a leading suite.", ["market leader"]),
        ("coupa.com", Engine.PERPLEXITY, "Coupa is widely used.", ["widely used", "easy setup"]),
    ]
    db.record_judgements(
        [
            MentionJudgement(
                prompt_id=PROMPT,
                run_id=RUN,
                engine=engine,
                captured_at=AT,
                entity=entity,
                term=entity,
                sentence_sha1=sentence_key(text),
                sentence=text,
                status="ok",
                polarity="positive",
                attributes=phrases,
                confidence=0.9,
                model="test-judge",
                rubric_version=RUBRIC_VERSION,
                judged_at=AT,
            )
            for entity, engine, text, phrases in rows
        ]
    )
    themes = ThemeStore(db.path)
    themes.add_themes(
        [
            BrandTheme(project_id=project.id, theme_key=key, label=label, proposed_label=label)
            for key, label in (("reputation", "Reputation"), ("setup", "Setup"))
        ]
    )
    themes.file(
        [
            ThemePhrase(project_id=project.id, phrase=phrase, theme_key=key)
            for phrase, key in (
                ("market leader", "reputation"),
                ("widely used", "reputation"),
                ("easy setup", "setup"),
            )
        ]
    )
    return themes


def _theme(body: dict, key: str) -> dict:
    return next(t for t in body["themes"] if t["theme_key"] == key)


def test_themes_before_a_pass_say_they_are_not_built(client, store, project, db) -> None:
    _seed(db)
    _track(store, db, project)
    res = client.get(_url(project) + "/themes")
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["built"], body["themes"]) == (False, [])
    assert body["scope"]["answers"] == 2
    assert body["quotes_for"] == "GEP"


def test_themes_count_the_projects_stored_sentences(client, store, project, db) -> None:
    _themed(store, db, project)
    body = client.get(_url(project) + "/themes").json()
    assert body["built"] is True
    reputation = _theme(body, "reputation")
    assert (reputation["status"], reputation["client"]["positive"]) == ("pending", 1)
    assert [(r["positive"], r["owner"]) for r in reputation["rivals"]] == [(1, "competitor")]
    assert [q["sentence"] for q in reputation["quotes"]] == ["GEP SMART is a leading suite."]
    assert _theme(body, "setup")["client"]["positive"] == 0
    assert body["coverage"]["sentences"] == 2
    rival = reputation["rivals"][0]["brand"]
    about = client.get(_url(project) + "/themes", params={"brand": rival, "quotes": 1}).json()
    assert [q["sentence"] for q in _theme(about, "reputation")["quotes"]] == [
        "Coupa is widely used."
    ]
    one = client.get(_url(project) + "/themes", params={"engine": "PERPLEXITY"}).json()
    assert _theme(one, "reputation")["client"]["positive"] == 0


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"period": "soon"}, 400),
        ({"brand": "Nobody Inc"}, 400),
        ({"from": "2026-09-11", "to": "2026-09-10"}, 400),
        ({"names": "everyone"}, 422),
        ({"quotes": 11}, 422),
        ({"quotes": -1}, 422),
    ],
)
def test_bad_theme_input_is_refused(client, project, db, params, status) -> None:
    _seed(db)
    assert client.get(_url(project) + "/themes", params=params).status_code == status


def test_themes_of_an_unknown_project_are_not_found(client) -> None:
    assert client.get("/api/projects/nope/brand-performance/themes").status_code == 404
    res = client.put("/api/projects/nope/brand-performance/themes/x", json={"status": "approved"})
    assert res.status_code == 404


def test_reading_themes_writes_nothing(client, store, project, db) -> None:
    _themed(store, db, project)
    with sqlite3.connect(db.path) as conn:
        before = list(conn.iterdump())
    assert client.get(_url(project) + "/themes").status_code == 200
    with sqlite3.connect(db.path) as conn:
        assert list(conn.iterdump()) == before


def test_a_theme_can_be_approved_renamed_and_dismissed(client, store, project, db) -> None:
    themes = _themed(store, db, project)
    url = _url(project) + "/themes/reputation"
    approved = client.put(url, json={"status": "approved", "decided_by": "ana"})
    assert approved.status_code == 200, approved.text
    assert (approved.json()["status"], approved.json()["decided_by"]) == ("approved", "ana")
    renamed = client.put(url, json={"label": "  standing in the   market "})
    assert renamed.json()["label"] == "Standing in the market"
    assert renamed.json()["proposed_label"] == "Reputation"
    assert renamed.json()["status"] == "approved"
    both = client.put(
        _url(project) + "/themes/setup", json={"status": "dismissed", "label": "Setup time"}
    )
    assert (both.json()["status"], both.json()["label"]) == ("dismissed", "Setup time")
    shown = client.get(_url(project) + "/themes").json()
    assert _theme(shown, "reputation")["label"] == "Standing in the market"
    assert _theme(shown, "setup")["quotes"] == []
    assert {t.theme_key: t.status for t in themes.themes(project.id)} == {
        "reputation": "approved",
        "setup": "dismissed",
    }


def test_a_theme_can_be_merged_into_another(client, store, project, db) -> None:
    themes = _themed(store, db, project)
    res = client.put(_url(project) + "/themes/setup", json={"merge_into": "reputation"})
    assert res.status_code == 200, res.text
    assert res.json()["theme_key"] == "reputation"
    assert [t.theme_key for t in themes.themes(project.id)] == ["reputation"]
    assert {p.theme_key for p in themes.phrases(project.id)} == {"reputation"}


@pytest.mark.parametrize(
    ("key", "body", "status"),
    [
        ("reputation", {}, 400),
        ("reputation", {"label": "GEP quality"}, 400),  # a tracked brand's name
        ("reputation", {"label": "see https://x.example"}, 400),
        ("reputation", {"label": "x"}, 400),
        ("reputation", {"merge_into": "reputation"}, 400),
        ("reputation", {"merge_into": "setup", "status": "approved"}, 400),
        ("reputation", {"merge_into": "nope"}, 404),
        ("nope", {"status": "approved"}, 404),
        ("reputation", {"status": "published"}, 422),
        ("reputation", {"label": "a" * 81}, 422),
        ("reputation", {"status": "approved", "extra": 1}, 422),
    ],
)
def test_a_ruling_that_cannot_be_applied_changes_nothing(
    client, store, project, db, key, body, status
) -> None:
    themes = _themed(store, db, project)
    before = (themes.themes(project.id), themes.phrases(project.id))
    res = client.put(_url(project) + f"/themes/{key}", json=body)
    assert res.status_code == status, res.text
    assert (themes.themes(project.id), themes.phrases(project.id)) == before


# -- priorities and advice (ADR 0042) -------------------------------------------------


def _advised(store, db, project, **given) -> AdviceStore:
    """One hand-made card for the seeded month, as a pass would have stored it."""
    _seed(db)
    _track(store, db, project)
    cards = AdviceStore(db.path)
    fields: dict[str, object] = {
        "project_id": project.id,
        "advice_id": "a1",
        "period": "2026-09",
        "scope_hash": "an-older-scope",
        "priority_key": "behind-leader",
        "section": "performance",
        "title": "Coupa is named in more answers",
        "body": "GEP is named in 1 of 2 answers.",
        "steps": ["Publish a comparison page."],
        "facts": [
            AdviceFact(fact_id="scope", statement="2 answers to 1 question."),
            AdviceFact(
                fact_id="named:GEP",
                statement="GEP is named in 1 of 2 answers (50%).",
                brand="GEP",
                hits=1,
                total=2,
                value=0.5,
            ),
        ],
        "model": "test-writer",
        "created_at": AT,
    }
    cards.add(AdviceCard.model_validate(fields | given))
    return cards


def test_advice_before_a_pass_lists_what_was_counted(client, store, project, db) -> None:
    _seed(db)
    _track(store, db, project)
    res = client.get(_url(project) + "/advice")
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["scope"]["answers"], body["scope"]["period"]) == (2, "2026-09")
    assert (body["filtered"], body["cards"]) == (False, [])
    assert len(body["scope_hash"]) == 16  # noqa: PLR2004
    # Two answers settle nothing: no gap is listed, and the page says why.
    assert body["priorities"] == []
    assert any("too close to call" in note for note in body["notes"])
    assert any("No advice has been written" in note for note in body["notes"])


def test_a_stored_card_is_set_beside_todays_facts(client, store, project, db) -> None:
    _advised(store, db, project)
    body = client.get(_url(project) + "/advice").json()
    (card,) = body["cards"]
    assert (card["advice_id"], card["status"], card["model"]) == ("a1", "pending", "test-writer")
    assert card["steps"] == ["Publish a comparison page."]
    # Written for another set of answers, about a gap that is no longer listed.
    assert (card["current"], card["closed"]) == (False, True)
    assert [m["fact_id"] for m in card["moved"]] == ["scope", "named:GEP"]

    scope_hash = body["scope_hash"]
    _advised(
        store, db, project, advice_id="a2", scope_hash=scope_hash, created_at=AT.replace(day=11)
    )
    (newest,) = client.get(_url(project) + "/advice").json()["cards"]
    assert (newest["advice_id"], newest["current"]) == ("a2", True)


def test_advice_is_left_out_while_a_filter_is_on(client, store, project, db) -> None:
    _advised(store, db, project)
    for params in ({"engine": "PERPLEXITY"}, {"topic": "Suites"}, {"names": "client"}):
        body = client.get(_url(project) + "/advice", params=params).json()
        assert (body["filtered"], body["cards"]) == (True, []), params
        assert any("filter" in note for note in body["notes"]), params
    other = client.get(_url(project) + "/advice", params={"period": "2026-W36"}).json()
    assert (other["scope"]["answers"], other["cards"], other["priorities"]) == (0, [], [])


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"period": "soon"}, 400),
        ({"from": "2026-09-11", "to": "2026-09-10"}, 400),
        ({"names": "everyone"}, 422),
        ({"engine": "ALTAVISTA"}, 422),
        ({"topic": "t" * 301}, 422),
    ],
)
def test_bad_advice_input_is_refused(client, project, db, params, status) -> None:
    _seed(db)
    assert client.get(_url(project) + "/advice", params=params).status_code == status


def test_advice_of_an_unknown_project_is_not_found(client) -> None:
    assert client.get("/api/projects/nope/brand-performance/advice").status_code == 404
    res = client.put("/api/projects/nope/brand-performance/advice/a1", json={"status": "approved"})
    assert res.status_code == 404


def test_reading_advice_writes_nothing(client, store, project, db) -> None:
    _advised(store, db, project)
    with sqlite3.connect(db.path) as conn:
        before = list(conn.iterdump())
    assert client.get(_url(project) + "/advice").status_code == 200
    with sqlite3.connect(db.path) as conn:
        assert list(conn.iterdump()) == before


def test_a_card_can_be_approved_dismissed_and_put_back(client, store, project, db) -> None:
    cards = _advised(store, db, project)
    url = _url(project) + "/advice/a1"

    res = client.put(url, json={"status": "approved", "decided_by": "ana"})
    assert res.status_code == 200, res.text
    assert (res.json()["status"], res.json()["decided_by"]) == ("approved", "ana")
    assert res.json()["body"] == "GEP is named in 1 of 2 answers."
    (shown,) = client.get(_url(project) + "/advice").json()["cards"]
    assert shown["status"] == "approved"

    assert client.put(url, json={"status": "dismissed"}).json()["status"] == "dismissed"
    assert client.put(url, json={"status": "pending"}).json()["status"] == "pending"
    kept = cards.card(project.id, "a1")
    assert kept is not None
    assert (kept.status, kept.title) == ("pending", "Coupa is named in more answers")


@pytest.mark.parametrize(
    ("advice_id", "body", "status"),
    [
        ("nope", {"status": "approved"}, 404),
        ("a1", {}, 422),
        ("a1", {"status": "published"}, 422),
        ("a1", {"status": "approved", "decided_by": "a" * 81}, 422),
        ("a1", {"status": "approved", "body": "Other words."}, 422),  # the text is not editable
    ],
)
def test_a_card_ruling_that_cannot_be_applied_changes_nothing(
    client, store, project, db, advice_id, body, status
) -> None:
    cards = _advised(store, db, project)
    before = cards.cards(project.id)
    res = client.put(_url(project) + f"/advice/{advice_id}", json=body)
    assert res.status_code == status, res.text
    assert cards.cards(project.id) == before


# -- the Sentiment tab (ADR 0044) ---------------------------------------------------


def test_sentiment_counts_the_projects_sentences_and_takes_the_filters(
    client, store, project, db
) -> None:
    _themed(store, db, project)
    url = _url(project) + "/sentiment"
    body = client.get(url).json()
    assert [b["owner"] for b in body["brands"]] == ["client", "competitor"]
    assert body["total_sentences"] == 2
    one = client.get(url, params={"engine": "PERPLEXITY", "limit": 1}).json()
    assert [b["owner"] for b in one["brands"]] == ["competitor"]
    assert client.get(url, params={"names": "client"}).json()["sentences"] == []


@pytest.mark.parametrize(
    "params", [{"limit": 0}, {"limit": 20_001}, {"engine": "NOPE"}, {"names": "x"}]
)
def test_bad_sentiment_input_is_refused(client, project, params) -> None:
    assert client.get(_url(project) + "/sentiment", params=params).status_code == 422


def test_sentiment_of_an_unknown_project_is_not_found(client) -> None:
    assert client.get("/api/projects/nope/brand-performance/sentiment").status_code == 404


def test_reading_sentiment_writes_nothing(client, store, project, db) -> None:
    _themed(store, db, project)
    with sqlite3.connect(db.path) as conn:
        before = list(conn.iterdump())
    assert client.get(_url(project) + "/sentiment").status_code == 200
    with sqlite3.connect(db.path) as conn:
        assert list(conn.iterdump()) == before
