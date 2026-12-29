"""The visibility route: scope from the project, filters, and the error mappings."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from src.integrations.schemas import Citation, Engine
from src.modules.control_plane.app import create_app
from src.modules.control_plane.jobs import JobManager
from src.modules.control_plane.runner import ProjectRunner
from src.modules.control_plane.schemas import ProjectCreate
from src.modules.enrichment.schemas import DomainTraffic, KeywordVolume, LookupOutcome
from src.modules.enrichment.store import EnrichmentStore
from src.modules.prompt_tracking.schemas import (
    AnswerSample,
    DecisionStage,
    MasterPromptRecord,
    MentionSnippet,
    PromptType,
    SearchIntent,
    TrackerRunSummary,
    Verdict,
)
from tests.modules.control_plane.conftest import CLIENT, NOW
from tests.modules.control_plane.test_runner import FakePipeline

RUN = "run-vis001"
AT = datetime(2026, 9, 10, 9, tzinfo=UTC)
PROMPT = "pr-visib01"


def _seed(db) -> None:
    """One prompt, two platforms: named and cited on ChatGPT, a rival alone on Perplexity."""
    db.upsert_prompt(
        MasterPromptRecord(
            prompt_id=PROMPT,
            lob=CLIENT["lob"],
            subtopic="Suites",
            core_keyword="procurement software",
            search_volume=0,
            prompt_text="What is the best procurement software?",
            search_intent=SearchIntent.COMMERCIAL,
            decision_stage=DecisionStage.CONSIDERATION,
            prompt_type=PromptType.NON_BRANDED,
            web_triggers=True,
            verdict=Verdict.KEEP,
            verdict_reason="imported",
        ),
        "GEP",
    )
    db.record_run(
        TrackerRunSummary(
            run_id=RUN,
            lob=CLIENT["lob"],
            brand_name="GEP",
            started_at=AT,
            finished_at=AT + timedelta(minutes=5),
            prompts_selected=1,
            engine_calls=2,
            failed_engine_calls=0,
            candidates_generated=0,
            candidates_kept=0,
            estimated_cost_usd=0.01,
            semrush_units=0,
        )
    )

    def sample(engine: Engine, text: str, url: str, entity: str, term: str) -> AnswerSample:
        host = url.split("/")[2]
        return AnswerSample(
            prompt_id=PROMPT,
            engine=engine,
            model="test-model",
            captured_at=AT,
            web_triggered=True,
            client_cited="gep.com" in host,
            cited_domains=[host],
            answer_excerpt=text,
            answer_text=text,
            citation_links=[Citation(url=url, domain=host, position=1)],
            mention_detected=True,
            mentions=[MentionSnippet(entity=entity, term=term, snippet=text)],
        )

    db.record_samples(
        PROMPT,
        [
            sample(
                Engine.CHATGPT_SEARCH,
                "GEP SMART is a leading suite.",
                "https://www.gep.com/software?utm_source=chatgpt.com",
                "client",
                "GEP SMART",
            ),
            sample(
                Engine.PERPLEXITY,
                "Coupa is widely used.",
                "https://www.coupa.com/products",
                "coupa.com",
                "coupa",
            ),
        ],
        RUN,
    )


@pytest.fixture
def client(store, db, settings):
    runner = ProjectRunner(
        store, db, settings=settings, pipeline=FakePipeline(db=db), clock=lambda: NOW
    )
    jobs = JobManager(runner, store, autostart=False, clock=lambda: NOW)
    with TestClient(create_app(store, db, runner, jobs, settings=lambda: settings)) as tc:
        yield tc


def test_the_overview_is_built_from_the_projects_own_configuration(client, project, db) -> None:
    _seed(db)
    res = client.get(f"/api/projects/{project.id}/visibility")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["scope"]["lob"] == CLIENT["lob"]
    assert body["scope"]["brand"] == "GEP"
    assert body["scope"]["period"] == "2026-09"
    assert body["headline"]["visibility"] == {
        "hits": 1,
        "total": 2,
        "rate": 0.5,
        "low": pytest.approx(0.0945, abs=1e-3),
        "high": pytest.approx(0.9055, abs=1e-3),
    }
    assert [p["engine"] for p in body["platforms"]] == ["CHATGPT_SEARCH", "PERPLEXITY"]
    assert [p["url"] for p in body["cited_pages"]] == ["gep.com/software"]
    assert [r["engine"] for r in body["prompt_opportunities"]] == ["PERPLEXITY"]
    assert body["prompt_opportunities"][0]["rivals"] == ["coupa.com"]
    assert body["counters"]["performing_prompts"] == 1


def test_filters_narrow_the_scope(client, project, db) -> None:
    _seed(db)
    only = client.get(
        f"/api/projects/{project.id}/visibility", params={"engine": "PERPLEXITY", "limit": 1}
    ).json()
    assert only["scope"]["engines"] == ["PERPLEXITY"]
    assert only["headline"]["visibility"]["hits"] == 0

    both = client.get(
        f"/api/projects/{project.id}/visibility",
        params=[("engine", "PERPLEXITY"), ("engine", "CHATGPT_SEARCH"), ("period", "all")],
    ).json()
    assert both["scope"]["period"] == "all"
    assert both["headline"]["visibility"]["total"] == 2


def test_a_project_with_no_run_answers_with_an_empty_overview(client, project) -> None:
    res = client.get(f"/api/projects/{project.id}/visibility")
    assert res.status_code == 200
    body = res.json()
    assert body["headline"]["visibility"] == {
        "hits": 0,
        "total": 0,
        "rate": None,
        "low": None,
        "high": None,
    }
    assert body["notes"] == ["No run has been recorded for this line of business yet."]


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"period": "2026-13"}, 400),
        ({"period": "weekly"}, 400),
        ({"period": "nonsense"}, 422),
        ({"period": "2026-12-01"}, 422),
        ({"engine": "ALTAVISTA"}, 422),
        ({"limit": 0}, 422),
        ({"limit": 1001}, 422),
    ],
)
def test_bad_input_is_refused_before_any_read(client, project, params, status) -> None:
    assert client.get(f"/api/projects/{project.id}/visibility", params=params).status_code == status


def test_an_unknown_project_is_not_found(client) -> None:
    assert client.get("/api/projects/nope/visibility").status_code == 404


def test_the_route_writes_nothing(client, project, db) -> None:
    """A read that changed a row would make two reports of the same month disagree."""
    import sqlite3

    _seed(db)

    def counts() -> list[tuple[str, int]]:
        with sqlite3.connect(db.path) as conn:
            tables = [
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
                )
            ]
            return [(t, conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]) for t in tables]  # noqa: S608 - table names from sqlite_master

    before = counts()
    for _ in range(3):
        assert client.get(f"/api/projects/{project.id}/visibility").status_code == 200
    assert counts() == before


def _stored(db, database: str) -> None:
    """What an owner's enrichment pass would have left for one market."""
    vendor = EnrichmentStore(db.path)
    vendor.save_volume(
        KeywordVolume(
            keyword="what is the best procurement software",
            database=database,
            status=LookupOutcome.NO_DATA,
            fetched_at=AT,
        )
    )
    vendor.save_volume(
        KeywordVolume(
            keyword="procurement software",
            database=database,
            status=LookupOutcome.OK,
            search_volume=8000,
            fetched_at=AT,
        )
    )
    vendor.save_traffic(
        DomainTraffic(
            domain="gep.com",
            database=database,
            status=LookupOutcome.OK,
            organic_traffic=45_000,
            organic_keywords=9_100,
            fetched_at=AT,
        )
    )


def test_stored_volume_and_traffic_are_served_with_what_they_cover(client, project, db) -> None:
    _seed(db)
    _stored(db, "us")
    body = client.get(f"/api/projects/{project.id}/visibility").json()

    # The question has no volume of its own, so its core keyword's stands in.
    row = body["performing_prompts"][0]
    assert (row["volume_keyword"], row["volume_source"]) == ("procurement software", "seed")
    assert (row["search_volume"], row["ai_volume"]) == (8000, 920)
    assert body["headline"]["search_volume"] == 8000
    # ChatGPT 0.115 and Perplexity 0.01 of 8,000; the brand is named on ChatGPT only.
    assert (body["headline"]["ai_volume"], body["headline"]["audience"]) == (920 + 80, 920)
    source = body["cited_sources"][0]
    assert (source["domain"], source["traffic_status"]) == ("gep.com", "known")
    assert (source["organic_traffic"], source["organic_keywords"]) == (45_000, 9_100)
    assert body["source_opportunities"][0]["traffic_status"] == "not_looked_up"
    cover = body["enrichment"]
    assert (cover["database"], cover["volume_known"], cover["traffic_known"]) == ("us", 1, 1)
    assert cover["traffic_pending"] == 1


def test_a_project_is_read_against_its_own_markets_figures(client, store, db) -> None:
    _seed(db)
    _stored(db, "us")
    canadian = store.create_project(
        ProjectCreate(name="GEP Canada", client=CLIENT, locale={"country": "CA"})
    )
    body = client.get(f"/api/projects/{canadian.id}/visibility").json()

    # The US figures are on file; they are not Canada's.
    assert body["enrichment"]["database"] == "ca"
    assert body["headline"]["search_volume"] is None
    assert body["performing_prompts"][0]["volume_status"] == "not_looked_up"
    assert body["cited_sources"][0]["traffic_status"] == "not_looked_up"
