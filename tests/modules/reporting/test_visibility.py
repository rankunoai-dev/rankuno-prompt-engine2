"""Tests for the visibility overview (ADR 0034).

One small market is written through `TimeSeriesDB`, so the schema is the real
one, and every figure below was worked out by hand from the answers in
`seed`. What is pinned is arithmetic and honesty: pooled counts, which answers
count as naming the brand, which domains count as the client's, and what a
table leaves out.

December holds ten answers. ChatGPT answered four prompts twice (runs B and C);
the AI Overview answered two prompts once (run C) and failed a third.

    prompt  platform  answer                               named  cited  rivals
    P1      ChatGPT   "CARR and LDI lead"                  no     no     CARR, LDI
    P1      ChatGPT   "LDI is popular"                     no     no     LDI
    P2      ChatGPT   "Leasing spreads cost"               no     no     -
    P2      ChatGPT   "A lease is a contract"              no     no     -
    P3      ChatGPT   "Flynn's is well reviewed"           yes    yes    -
    P3      ChatGPT   "Flynn\u2019s has good service"      yes*   no     -
    P4      ChatGPT   "See the IRS rules"                  no     yes    -
    P4      ChatGPT   "Section 179 applies"                no     no     -
    P1      Overview  "Flynn's and CARR both lease"        yes    yes    CARR
    P2      Overview  (no text)                            no     no     -

    * stored as not named: the row predates the apostrophe rule.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src.core.sqlite import connect
from src.integrations.schemas import Citation, Engine
from src.modules.enrichment.schemas import (
    DomainTraffic,
    KeywordVolume,
    LookupOutcome,
    PromptKeyword,
)
from src.modules.enrichment.store import EnrichmentStore
from src.modules.prompt_tracking.mentions import detect_mentions
from src.modules.prompt_tracking.schemas import (
    AnswerSample,
    CitationSnapshot,
    ClientProfile,
    DecisionStage,
    MasterPromptRecord,
    MentionSnippet,
    PromptType,
    SearchIntent,
    TrackerRunSummary,
    Verdict,
)
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB
from src.modules.reporting.visibility import (
    PERIOD_ALL,
    Enrichment,
    VisibilityBrand,
    VisibilityOverview,
    build_overview,
    page_key,
    run_months,
)
from src.modules.reporting.visibility_inputs import load_enrichment, top_cited_domains
from src.modules.research.schemas import (
    BrandDecision,
    BrandKind,
    BrandScan,
    BrandSighting,
    DecisionStatus,
    DiscoveryResult,
    ScanStatus,
)
from src.modules.research.store import ResearchStore

LOB = "Copier Leasing"
CLIENT = ClientProfile(
    brand_name="Flynn's",
    aliases=["Flynns"],
    domains=["flynns.com"],
    competitor_domains=["carrxerox.com", "myldi.com"],
    competitor_names=["CARR", "LDI"],
    lob=LOB,
    seed_keywords=["copier leasing"],
)

P1, P2, P3, P4 = "pr-compan1", "pr-basics2", "pr-brand03", "pr-taxes04"
PROMPTS = {
    P1: ("best copier leasing companies", "Companies", SearchIntent.COMMERCIAL, False),
    P2: ("what is copier leasing", "Basics", SearchIntent.INFORMATIONAL, False),
    P3: ("is Flynn's a good copier company", "Companies", SearchIntent.COMMERCIAL, True),
    P4: ("copier lease tax rules", "Basics", SearchIntent.INFORMATIONAL, False),
}
RUN_NOV, RUN_B, RUN_C = "run-nov01", "run-decb2", "run-decc3"
NOV = datetime(2026, 11, 20, 9, tzinfo=UTC)
DEC_B = datetime(2026, 12, 5, 9, tzinfo=UTC)
DEC_C = datetime(2026, 12, 18, 9, tzinfo=UTC)
CHATGPT, OVERVIEW = Engine.CHATGPT_SEARCH, Engine.GOOGLE_AI_OVERVIEW

_UNSET: list[MentionSnippet] = []


def answer(
    prompt_id: str,
    engine: Engine,
    at: datetime,
    text: str,
    urls: tuple[str, ...] = (),
    *,
    stored: list[MentionSnippet] | None = None,
    keep_text: bool = True,
) -> AnswerSample:
    """One stored answer; `stored` overrides what capture would have detected."""
    mentions = detect_mentions(text, CLIENT) if stored is None else stored
    hosts = [u.split("/")[2] if "://" in u else u.split("/")[0] for u in urls]
    return AnswerSample(
        prompt_id=prompt_id,
        engine=engine,
        model="test-model",
        captured_at=at,
        web_triggered=bool(text),
        client_cited=any("flynns.com" in h for h in hosts),
        cited_domains=hosts,
        answer_excerpt=text[:400] if keep_text else "",
        answer_text=text if keep_text else "",
        citation_links=[
            Citation(url=u, domain=h, position=i + 1)
            for i, (u, h) in enumerate(zip(urls, hosts, strict=True))
        ],
        mention_detected=bool(mentions),
        mentions=mentions,
    )


def record_run(store: TimeSeriesDB, run_id: str, at: datetime, lob: str = LOB) -> None:
    store.record_run(
        TrackerRunSummary(
            run_id=run_id,
            lob=lob,
            brand_name=CLIENT.brand_name,
            started_at=at,
            finished_at=at + timedelta(minutes=10),
            prompts_selected=4,
            engine_calls=8,
            failed_engine_calls=0,
            candidates_generated=0,
            candidates_kept=0,
            estimated_cost_usd=0.1,
            semrush_units=0,
        )
    )


def add_prompt(
    store: TimeSeriesDB,
    prompt_id: str,
    text: str,
    topic: str,
    intent: SearchIntent = SearchIntent.INFORMATIONAL,
    *,
    branded: bool = False,
    lob: str = LOB,
    volume: int = 0,
) -> None:
    store.upsert_prompt(
        MasterPromptRecord(
            prompt_id=prompt_id,
            lob=lob,
            subtopic=topic,
            core_keyword=text,
            search_volume=volume,
            prompt_text=text,
            search_intent=intent,
            decision_stage=DecisionStage.CONSIDERATION,
            prompt_type=PromptType.BRANDED if branded else PromptType.NON_BRANDED,
            web_triggers=True,
            verdict=Verdict.KEEP,
            verdict_reason="imported",
        ),
        CLIENT.brand_name,
    )


def planned(
    store: TimeSeriesDB,
    prompt_id: str,
    engine: Engine,
    at: datetime,
    run_id: str,
    samples: int,
    failed: int = 0,
) -> None:
    """The snapshot a run writes per pair: how many samples it planned and lost."""
    store.record_snapshot(
        prompt_id,
        CitationSnapshot(
            engine=engine,
            model="test-model",
            captured_at=at,
            samples=samples,
            failed_samples=failed,
            web_trigger_rate=1.0,
            client_cited_samples=0,
            client_citation_rate=0.0,
            client_cited=False,
        ),
        run_id,
    )


def seed(path: Path) -> TimeSeriesDB:
    """The market in the module docstring, plus one November answer."""
    store = TimeSeriesDB(path)
    for prompt_id, (text, topic, intent, branded) in PROMPTS.items():
        add_prompt(store, prompt_id, text, topic, intent, branded=branded)
    for run_id, at in ((RUN_NOV, NOV), (RUN_B, DEC_B), (RUN_C, DEC_C)):
        record_run(store, run_id, at)

    store.record_samples(
        P1,
        [answer(P1, CHATGPT, NOV, "Flynn's is the top choice.", ("https://flynns.com/about",))],
        RUN_NOV,
    )
    december: dict[str, dict[str, list[AnswerSample]]] = {
        RUN_B: {
            P1: [
                answer(
                    P1,
                    CHATGPT,
                    DEC_B,
                    "CARR, LDI and Xerox lead the market.",
                    ("https://www.carrxerox.com/x", "https://www.yelp.com/a"),
                )
            ],
            P2: [
                answer(
                    P2,
                    CHATGPT,
                    DEC_B,
                    "Leasing spreads the cost, Xerox says.",
                    ("https://www.irs.gov/pub",),
                )
            ],
            P3: [
                answer(
                    P3,
                    CHATGPT,
                    DEC_B,
                    "Flynn's is well reviewed.",
                    ("https://flynns.com/printers?utm_source=openai", "https://www.yelp.com/b"),
                )
            ],
            P4: [
                answer(
                    P4,
                    CHATGPT,
                    DEC_B,
                    "See the IRS rules for leases.",
                    ("https://www.flynns.com/printers#rates",),
                )
            ],
        },
        RUN_C: {
            P1: [
                answer(
                    P1,
                    CHATGPT,
                    DEC_C,
                    "LDI is popular with offices; Xerox too.",
                    ("https://myldi.com/", "https://www.yelp.com/a?utm_source=chatgpt.com"),
                ),
                answer(
                    P1,
                    OVERVIEW,
                    DEC_C,
                    "Flynn's, CARR and Xerox all lease copiers.",
                    ("https://www.carrxerox.com/x", "https://www.flynns.com/"),
                ),
            ],
            P2: [
                answer(P2, CHATGPT, DEC_C, "A lease is a contract."),
                answer(P2, OVERVIEW, DEC_C, ""),
            ],
            # Typographic apostrophe, and the row says nobody was named: what
            # capture stored before the matcher learned the two are one.
            P3: [answer(P3, CHATGPT, DEC_C, "Flynn\u2019s has good service.", stored=_UNSET)],
            P4: [
                answer(
                    P4,
                    CHATGPT,
                    DEC_C,
                    "Section 179 applies, notes Flynn Office Solutions.",
                    ("https://www.irs.gov/pub",),
                )
            ],
        },
    }
    for run_id, by_prompt in december.items():
        for prompt_id, samples in by_prompt.items():
            store.record_samples(prompt_id, samples, run_id)
    # The AI Overview was asked P3 once and returned nothing that could be stored.
    planned(store, P3, OVERVIEW, DEC_C, RUN_C, samples=1, failed=1)
    return store


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    """A connection to the seeded market."""
    store = seed(tmp_path / "v.sqlite")
    connection = connect(store.path)
    yield connection
    connection.close()


@pytest.fixture
def december(conn: sqlite3.Connection) -> VisibilityOverview:
    return build_overview(conn, CLIENT)


# -- scope ---------------------------------------------------------------------


def test_default_period_is_the_newest_month_with_a_run(december: VisibilityOverview) -> None:
    scope = december.scope
    assert scope.period == "2026-12"
    assert scope.available_periods == ["2026-12", "2026-11"]
    assert [r.run_id for r in scope.runs] == [RUN_B, RUN_C]
    assert (scope.prompts, scope.pairs, scope.answers) == (4, 6, 10)
    assert scope.engines == ["CHATGPT_SEARCH", "GOOGLE_AI_OVERVIEW"]
    assert scope.brand == "Flynn's"


def test_a_month_can_be_asked_for_by_name(conn: sqlite3.Connection) -> None:
    november = build_overview(conn, CLIENT, period="2026-11")
    assert [r.run_id for r in november.scope.runs] == [RUN_NOV]
    assert november.headline.visibility.hits == 1
    assert november.headline.visibility.total == 1
    # One answer is not a sample of anything: a rate, and no interval.
    assert november.headline.visibility.rate == 1.0
    assert november.headline.visibility.low is None
    assert any("Fewer than 30" in note for note in november.notes)


def test_all_pools_every_run(conn: sqlite3.Connection) -> None:
    everything = build_overview(conn, CLIENT, period=PERIOD_ALL)
    assert everything.scope.period == "all"
    assert len(everything.scope.runs) == 3
    assert (everything.headline.visibility.hits, everything.headline.visibility.total) == (4, 11)


def test_a_month_with_no_run_is_empty_not_an_error(conn: sqlite3.Connection) -> None:
    quiet = build_overview(conn, CLIENT, period="2026-10")
    assert quiet.scope.runs == []
    assert quiet.headline.visibility.total == 0
    assert quiet.headline.visibility.rate is None
    assert quiet.performing_prompts == []
    assert quiet.notes == ["No run has been recorded for this line of business yet."]
    # The picker still offers the months that do hold runs.
    assert quiet.scope.available_periods == ["2026-12", "2026-11"]


@pytest.mark.parametrize("period", ["2026-13", "2026-00", "last week", "26-12", "2026-12-01", ""])
def test_a_malformed_period_is_refused(conn: sqlite3.Connection, period: str) -> None:
    if not period:
        # An empty string is "not given": the default, not an error.
        assert build_overview(conn, CLIENT, period=period).scope.period == "2026-12"
        return
    with pytest.raises(ValueError, match="period must be"):
        build_overview(conn, CLIENT, period=period)


def test_december_does_not_swallow_january(tmp_path: Path) -> None:
    """The month's upper bound is exclusive, and a year rolls over."""
    store = TimeSeriesDB(tmp_path / "edge.sqlite")
    add_prompt(store, P1, "best copier leasing companies", "Companies")
    edges = {
        "run-dec-first": datetime(2026, 12, 1, 0, 0, tzinfo=UTC),
        "run-dec-last0": datetime(2026, 12, 31, 23, 59, 59, tzinfo=UTC),
        "run-jan-first": datetime(2027, 1, 1, 0, 0, tzinfo=UTC),
    }
    for run_id, at in edges.items():
        record_run(store, run_id, at)
        store.record_samples(P1, [answer(P1, CHATGPT, at, f"Flynn's leads. {run_id}")], run_id)
    with closing(connect(store.path)) as connection:
        assert run_months(connection, LOB) == ["2027-01", "2026-12"]
        dec = build_overview(connection, CLIENT, period="2026-12")
        jan = build_overview(connection, CLIENT)
    assert [r.run_id for r in dec.scope.runs] == ["run-dec-first", "run-dec-last0"]
    assert [r.run_id for r in jan.scope.runs] == ["run-jan-first"]


def test_a_run_is_filed_under_its_utc_month(tmp_path: Path) -> None:
    """11:30 pm on 31 December in New York is already January in UTC."""
    store = TimeSeriesDB(tmp_path / "tz.sqlite")
    add_prompt(store, P1, "best copier leasing companies", "Companies")
    new_york = datetime.fromisoformat("2026-12-31T23:30:00-05:00")
    record_run(store, "run-nyeve01", new_york)
    store.record_samples(P1, [answer(P1, CHATGPT, new_york, "Flynn's leads.")], "run-nyeve01")
    with closing(connect(store.path)) as connection:
        assert run_months(connection, LOB) == ["2027-01"]
        assert build_overview(connection, CLIENT, period="2026-12").scope.runs == []


def test_another_market_is_never_in_scope(conn: sqlite3.Connection, tmp_path: Path) -> None:
    other = CLIENT.model_copy(update={"lob": "Mass Spectrometry"})
    empty = build_overview(conn, other)
    assert empty.scope.runs == []
    assert empty.scope.available_periods == []


# -- the headline --------------------------------------------------------------


def test_visibility_is_pooled_and_carries_its_interval(december: VisibilityOverview) -> None:
    visibility = december.headline.visibility
    assert (visibility.hits, visibility.total, visibility.rate) == (3, 10, 0.3)
    assert visibility.low is not None
    assert visibility.high is not None
    assert visibility.low < 0.3 < visibility.high
    # Wilson 95% for 3 of 10.
    assert visibility.low == pytest.approx(0.1078, abs=5e-4)
    assert visibility.high == pytest.approx(0.6032, abs=5e-4)


def test_the_mean_of_platforms_is_shown_beside_the_pooled_rate(
    december: VisibilityOverview,
) -> None:
    """ChatGPT 2 of 8 and the Overview 1 of 2 average to 37.5%; pooled it is 30%."""
    rates = {p.engine: p.visibility.rate for p in december.platforms}
    assert rates == {"CHATGPT_SEARCH": 0.25, "GOOGLE_AI_OVERVIEW": 0.5}
    assert december.headline.visibility_mean_of_platforms == 0.375
    assert december.headline.visibility.rate == 0.3


def test_branded_prompts_are_reported_apart(december: VisibilityOverview) -> None:
    assert december.scope.branded_prompts == 1
    apart = december.headline.non_branded_visibility
    assert apart is not None
    assert (apart.hits, apart.total) == (1, 8)


def test_citations_and_pairs(december: VisibilityOverview) -> None:
    headline = december.headline
    assert (headline.citations.hits, headline.citations.total) == (3, 10)
    assert headline.mention_pairs == 2
    assert headline.citation_pairs == 3
    assert headline.cited_without_mention == 1
    assert headline.cited_pages == 2


def test_the_text_recovers_a_mention_the_stored_row_missed(
    december: VisibilityOverview,
) -> None:
    assert december.scope.recovered_mentions == 1
    row = next(r for r in december.performing_prompts if r.prompt_id == P3)
    assert row.mentioned_answers == 2
    assert any("stored at capture" in note for note in december.notes)


def test_a_stored_mention_survives_when_no_text_was_kept(tmp_path: Path) -> None:
    """Captures older than the answer-text column have only the stored verdict."""
    store = TimeSeriesDB(tmp_path / "old.sqlite")
    add_prompt(store, P1, "best copier leasing companies", "Companies")
    record_run(store, RUN_B, DEC_B)
    named = [MentionSnippet(entity="client", term="Flynn's", snippet="Flynn's leads.")]
    rival = [MentionSnippet(entity="CARR", term="CARR", snippet="CARR leads.")]
    store.record_samples(
        P1,
        [
            answer(P1, CHATGPT, DEC_B, "x", stored=named, keep_text=False),
            answer(P1, CHATGPT, DEC_B + timedelta(minutes=1), "y", stored=rival, keep_text=False),
        ],
        RUN_B,
    )
    with closing(connect(store.path)) as connection:
        # Two answers with no text would collapse into one; they are two captures.
        overview = build_overview(connection, CLIENT, collapse_identical=False)
    assert (overview.headline.visibility.hits, overview.headline.visibility.total) == (1, 2)
    assert overview.scope.recovered_mentions == 0
    assert overview.scope.empty_answers == 2
    assert overview.performing_prompts[0].rivals == ["CARR"]


# -- platforms -----------------------------------------------------------------


def test_platform_rows(december: VisibilityOverview) -> None:
    chatgpt, overview = december.platforms
    assert (chatgpt.engine, chatgpt.answers, chatgpt.empty_answers) == ("CHATGPT_SEARCH", 8, 0)
    assert (overview.engine, overview.answers, overview.empty_answers) == (
        "GOOGLE_AI_OVERVIEW",
        2,
        1,
    )
    assert (chatgpt.mention_pairs, overview.mention_pairs) == (1, 1)
    assert chatgpt.share_of_mentions == pytest.approx(0.6667, abs=1e-4)
    assert overview.share_of_mentions == pytest.approx(0.3333, abs=1e-4)
    assert (chatgpt.citations.hits, overview.citations.hits) == (2, 1)
    # Each platform cited one of the two client pages: the shares overlap by design.
    assert (chatgpt.cited_pages, overview.cited_pages) == (1, 1)
    assert (chatgpt.cited_pages_share, overview.cited_pages_share) == (0.5, 0.5)


def test_the_engine_filter_narrows_every_figure(conn: sqlite3.Connection) -> None:
    only = build_overview(conn, CLIENT, engines=["google_ai_overview"])
    assert only.scope.engines == ["GOOGLE_AI_OVERVIEW"]
    assert (only.headline.visibility.hits, only.headline.visibility.total) == (1, 2)
    assert [p.engine for p in only.platforms] == ["GOOGLE_AI_OVERVIEW"]
    assert only.platforms[0].share_of_mentions == 1.0


def test_a_platform_never_sampled_gives_a_note_not_a_crash(conn: sqlite3.Connection) -> None:
    nothing = build_overview(conn, CLIENT, engines=["PERPLEXITY"])
    assert nothing.headline.visibility.total == 0
    assert nothing.platforms == []
    assert nothing.notes == ["The runs in this period hold no answers for the platforms asked for."]


def test_a_failed_pair_is_named_and_an_unasked_pair_is_not(
    december: VisibilityOverview,
) -> None:
    """P3 was planned on the Overview and lost; P4 was never asked there."""
    assert december.scope.unanswered_pairs == 1
    assert any("planned and hold no stored answer" in note for note in december.notes)


# -- prompts -------------------------------------------------------------------


def test_pairs_sort_into_performing_opportunity_and_open_field(
    december: VisibilityOverview,
) -> None:
    performing = {(r.prompt_id, r.engine) for r in december.performing_prompts}
    assert performing == {
        (P3, "CHATGPT_SEARCH"),
        (P4, "CHATGPT_SEARCH"),
        (P1, "GOOGLE_AI_OVERVIEW"),
    }
    assert [(r.prompt_id, r.engine) for r in december.prompt_opportunities] == [
        (P1, "CHATGPT_SEARCH")
    ]
    counters = december.counters
    assert (counters.performing_prompts, counters.prompt_opportunities) == (3, 1)
    assert counters.open_field_pairs == 2


def test_an_opportunity_row_names_its_rivals_and_counts_its_sources(
    december: VisibilityOverview,
) -> None:
    row = december.prompt_opportunities[0]
    assert row.rivals == ["CARR", "LDI"]
    assert (row.answers, row.mentioned_answers, row.cited_answers) == (2, 0, 0)
    # carrxerox.com, myldi.com and yelp.com; the two Yelp links are one page.
    assert (row.sources, row.urls) == (3, 3)
    assert (row.topic, row.intent, row.branded) == ("Companies", "COMMERCIAL", False)


def test_a_citation_without_a_mention_still_counts_as_present(
    december: VisibilityOverview,
) -> None:
    row = next(r for r in december.performing_prompts if r.prompt_id == P4)
    assert (row.mentioned_answers, row.cited_answers) == (0, 1)


def test_performing_prompts_lead_with_the_most_named(december: VisibilityOverview) -> None:
    assert december.performing_prompts[0].prompt_id == P3
    assert december.performing_prompts[-1].prompt_id == P4


# -- topics --------------------------------------------------------------------


def test_topics_pool_their_prompts(december: VisibilityOverview) -> None:
    assert [t.topic for t in december.performing_topics] == ["Companies"]
    companies = december.performing_topics[0]
    assert (companies.prompts, companies.answers) == (2, 5)
    assert (companies.visibility.hits, companies.visibility.rate) == (3, 0.6)
    assert companies.mention_pairs == 2
    assert companies.intents == {"COMMERCIAL": 2}
    assert (companies.opportunity_pairs, companies.opportunity_prompts) == (1, 1)
    assert companies.rivals == ["CARR", "LDI"]


def test_a_topic_with_no_mention_is_not_performing(december: VisibilityOverview) -> None:
    """Basics is cited once and never named: it is in neither topic table."""
    assert december.counters.performing_topics == 1
    assert [t.topic for t in december.topic_opportunities] == ["Companies"]


# -- sources and pages -----------------------------------------------------------


def test_cited_sources_are_the_domains_beside_a_mention(december: VisibilityOverview) -> None:
    rows = {r.domain: r for r in december.cited_sources}
    assert list(rows) == ["flynns.com", "carrxerox.com", "yelp.com"]
    assert (rows["flynns.com"].answers, rows["flynns.com"].prompts) == (2, 2)
    assert (rows["flynns.com"].urls, rows["flynns.com"].kind) == (2, "client")
    assert rows["carrxerox.com"].kind == "competitor"
    assert (rows["carrxerox.com"].rivals, rows["carrxerox.com"].rival_answers) == (["CARR"], 1)
    assert rows["yelp.com"].kind == "other"


def test_source_opportunities_exclude_what_already_sits_beside_the_brand(
    december: VisibilityOverview,
) -> None:
    """Yelp and CARR's site were cited beside the brand once; only the rest are gaps."""
    rows = {r.domain: r for r in december.source_opportunities}
    assert list(rows) == ["irs.gov", "myldi.com"]
    assert (rows["irs.gov"].answers, rows["irs.gov"].prompts, rows["irs.gov"].urls) == (2, 2, 1)
    assert (rows["myldi.com"].kind, rows["myldi.com"].rivals) == ("competitor", ["LDI"])
    assert "flynns.com" not in rows


def test_cited_pages_merge_tracking_and_fragments(december: VisibilityOverview) -> None:
    pages = [(r.url, r.prompts, r.answers, r.engines) for r in december.cited_pages]
    assert pages == [
        ("flynns.com/printers", 2, 2, ["CHATGPT_SEARCH"]),
        ("flynns.com/", 1, 1, ["GOOGLE_AI_OVERVIEW"]),
    ]


@pytest.mark.parametrize(
    ("url", "key"),
    [
        ("https://www.Flynns.com/printers?utm_source=openai", "flynns.com/printers"),
        ("https://flynns.com/printers/#rates", "flynns.com/printers"),
        ("flynns.com/printers", "flynns.com/printers"),
        ("//flynns.com/printers", "flynns.com/printers"),
        ("https://flynns.com", "flynns.com/"),
        ("https://youtube.com/watch?v=b&utm_medium=x&v=a", "youtube.com/watch?v=a&v=b"),
        ("https://x.com/p?gclid=1&srsltid=2&fbclid=3", "x.com/p"),
        ("https://x.com/p?UTM_Source=a&id=7", "x.com/p?id=7"),
        ("  ", ""),
    ],
)
def test_page_key(url: str, key: str) -> None:
    assert page_key(url) == key


def test_page_key_survives_a_link_that_cannot_be_parsed() -> None:
    """One malformed link must not take the page down."""
    assert page_key("https://[not-an-address/path") == "https://[not-an-address/path"


# -- who owns a domain -----------------------------------------------------------


def test_a_domain_configured_as_a_url_still_counts(conn: sqlite3.Connection) -> None:
    as_url = CLIENT.model_copy(update={"domains": ["https://www.Flynns.com/"]})
    assert build_overview(conn, as_url).headline.citations.hits == 3


def test_a_client_on_a_subdomain_owns_only_that_subdomain(tmp_path: Path) -> None:
    store = TimeSeriesDB(tmp_path / "sub.sqlite")
    add_prompt(store, P1, "best newsletters", "Media")
    record_run(store, RUN_B, DEC_B)
    hosted = CLIENT.model_copy(update={"domains": ["flynns.substack.com"]})
    store.record_samples(
        P1,
        [
            answer(P1, CHATGPT, DEC_B, "One.", ("https://flynns.substack.com/p/a",)),
            answer(
                P1,
                CHATGPT,
                DEC_B + timedelta(minutes=1),
                "Two.",
                ("https://other.substack.com/p/b", "https://substack.com/home"),
            ),
        ],
        RUN_B,
    )
    with closing(connect(store.path)) as connection:
        overview = build_overview(connection, hosted)
    assert overview.headline.citations.hits == 1
    assert [p.url for p in overview.cited_pages] == ["flynns.substack.com/p/a"]
    # The platform everybody shares is not the client's.
    assert all(r.kind != "client" for r in overview.source_opportunities)


def test_a_lookalike_domain_is_not_the_client(tmp_path: Path) -> None:
    store = TimeSeriesDB(tmp_path / "look.sqlite")
    add_prompt(store, P1, "best copier leasing companies", "Companies")
    record_run(store, RUN_B, DEC_B)
    store.record_samples(
        P1,
        [
            answer(
                P1,
                CHATGPT,
                DEC_B,
                "Nothing here.",
                ("https://notflynns.com/a", "https://flynns.com.evil.example/b"),
            )
        ],
        RUN_B,
    )
    with closing(connect(store.path)) as connection:
        assert build_overview(connection, CLIENT).headline.citations.hits == 0


# -- rivals ----------------------------------------------------------------------


def test_a_cited_rival_makes_an_opportunity_without_being_named(tmp_path: Path) -> None:
    store = TimeSeriesDB(tmp_path / "rival.sqlite")
    add_prompt(store, P1, "best copier leasing companies", "Companies")
    record_run(store, RUN_B, DEC_B)
    store.record_samples(
        P1,
        [answer(P1, CHATGPT, DEC_B, "Several firms lease.", ("https://www.myldi.com/lease",))],
        RUN_B,
    )
    with closing(connect(store.path)) as connection:
        overview = build_overview(connection, CLIENT)
    assert overview.prompt_opportunities[0].rivals == ["LDI"]


def test_names_and_domains_of_unequal_length_are_not_zipped(tmp_path: Path) -> None:
    """Three domains, five names: `shimadzu.com` must not be labelled with a Waters product."""
    sciex = ClientProfile(
        brand_name="SCIEX",
        domains=["sciex.com"],
        competitor_domains=["waters.com", "shimadzu.com", "agilent.com"],
        competitor_names=["Waters Corporation", "Xevo", "Shimadzu", "LCMS-8060", "Ultivo"],
        lob=LOB,
        seed_keywords=["mass spectrometry"],
    )
    store = TimeSeriesDB(tmp_path / "names.sqlite")
    add_prompt(store, P1, "best triple quad", "Instruments")
    record_run(store, RUN_B, DEC_B)
    store.record_samples(
        P1,
        [
            answer(
                P1,
                CHATGPT,
                DEC_B,
                "Options exist.",
                (
                    "https://www.shimadzu.com/a",
                    "https://www.waters.com/b",
                    "https://www.agilent.com/c",
                ),
                stored=_UNSET,
            )
        ],
        RUN_B,
    )
    with closing(connect(store.path)) as connection:
        overview = build_overview(connection, sciex)
    # Agilent has no name of its own in the list, so it keeps its domain.
    assert overview.prompt_opportunities[0].rivals == [
        "Shimadzu",
        "Waters Corporation",
        "agilent.com",
    ]
    assert any("More competitor names than competitor domains" in n for n in overview.notes)


def test_no_configured_rival_is_said_out_loud(conn: sqlite3.Connection) -> None:
    alone = CLIENT.model_copy(update={"competitor_domains": [], "competitor_names": []})
    overview = build_overview(conn, alone, engines=["GOOGLE_AI_OVERVIEW"])
    # The stored rows still carry CARR from capture, so the note must not claim otherwise.
    assert not any("No competitor is configured" in n for n in overview.notes)

    store_free = build_overview(
        conn, alone.model_copy(update={"lob": LOB}), period="2026-11", engines=["CHATGPT_SEARCH"]
    )
    assert any("No competitor is configured" in n for n in store_free.notes)
    assert store_free.prompt_opportunities == []


# -- limits and repeats ------------------------------------------------------------


def test_the_row_limit_cuts_tables_and_never_the_counters(conn: sqlite3.Connection) -> None:
    cut = build_overview(conn, CLIENT, limit=1)
    assert len(cut.performing_prompts) == 1
    assert len(cut.cited_sources) == 1
    assert len(cut.cited_pages) == 1
    assert cut.counters.performing_prompts == 3
    assert cut.counters.cited_sources == 3
    assert cut.counters.cited_pages == 2
    # The headline is computed before any cut.
    assert cut.headline.cited_pages == 2
    assert build_overview(conn, CLIENT, limit=0).counters.performing_prompts == 3


def test_a_byte_identical_answer_is_one_observation(tmp_path: Path) -> None:
    store = TimeSeriesDB(tmp_path / "same.sqlite")
    add_prompt(store, P1, "best copier leasing companies", "Companies")
    record_run(store, RUN_B, DEC_B)
    store.record_samples(
        P1,
        [
            answer(P1, CHATGPT, DEC_B + timedelta(minutes=i), "Flynn's leads the market.")
            for i in range(3)
        ],
        RUN_B,
    )
    with closing(connect(store.path)) as connection:
        once = build_overview(connection, CLIENT)
        thrice = build_overview(connection, CLIENT, collapse_identical=False)
    assert (once.scope.answers, once.scope.collapsed) == (1, 2)
    assert any("byte-identical" in note for note in once.notes)
    assert (thrice.scope.answers, thrice.scope.collapsed) == (3, 0)


def test_a_prompt_with_no_section_gets_a_named_bucket(tmp_path: Path) -> None:
    store = TimeSeriesDB(tmp_path / "nosec.sqlite")
    add_prompt(store, P1, "best copier leasing companies", "placeholder")
    record_run(store, RUN_B, DEC_B)
    store.record_samples(P1, [answer(P1, CHATGPT, DEC_B, "Flynn's leads.")], RUN_B)
    with closing(connect(store.path)) as connection:
        # The pipeline never writes an empty section; a hand-loaded row can hold one.
        connection.execute("UPDATE prompts SET subtopic = ''")
        connection.commit()
        overview = build_overview(connection, CLIENT)
    assert overview.performing_topics[0].topic == "(no section)"
    assert overview.performing_prompts[0].topic == "(no section)"


def test_a_malformed_stored_row_does_not_take_the_page_down(tmp_path: Path) -> None:
    """Hand-edited JSON, a link with no URL, a non-list: each is skipped, none raises."""
    store = seed(tmp_path / "bad.sqlite")
    with closing(connect(store.path)) as connection:
        connection.execute(
            "UPDATE answer_samples SET citation_links = ?, mentions = ? "
            "WHERE prompt_id = ? AND engine = ?",
            (
                '[{"url": ""}, "junk", {"url": "not a url at all"}, 7]',
                "{not json",
                P2,
                "CHATGPT_SEARCH",
            ),
        )
        connection.commit()
        overview = build_overview(connection, CLIENT)
    assert overview.scope.answers == 10
    assert overview.headline.visibility.hits == 3


# -- brands nobody configured (ADR 0033 rows, read by this page) ---------------------
#
# A discovery pass read seven of December's nine answers that have text:
#
#     answer                    brands it names
#     P1 ChatGPT, run B         CARR*, LDI*, Xerox, Yelp (a source)
#     P1 ChatGPT, run C         LDI*, Xerox
#     P2 ChatGPT, run B         Xerox
#     P2 ChatGPT, run C         (none)
#     P3 ChatGPT, run B         Flynn's*, Canon (a product)
#     P3 ChatGPT, run C         Flynn's*
#     P1 Overview, run C        Flynn's*, CARR*, Xerox
#
#     * already configured: the client or a listed competitor.
#
# Both P4 answers are unread, and a November answer names Ricoh.


def sighting(
    prompt_id: str,
    engine: Engine,
    at: datetime,
    run_id: str,
    name: str,
    *,
    order: int = 1,
    kind: BrandKind = BrandKind.COMPANY,
    known_as: str = "",
) -> BrandSighting:
    return BrandSighting(
        prompt_id=prompt_id,
        run_id=run_id,
        engine=engine,
        captured_at=at,
        brand_key=name.casefold().replace("'", ""),
        name=name,
        kind=kind,
        as_written=[name],
        occurrences=1,
        first_offset=0,
        order=order,
        known_as=known_as,
        model="test-judge",
        rubric_version="test.1",
    )


def key(prompt_id: str, engine: Engine, at: datetime, run_id: str) -> tuple[str, str, str, str]:
    return (prompt_id, run_id, engine.value, at.isoformat())


SIGHTINGS = [
    sighting(P1, CHATGPT, DEC_B, RUN_B, "CARR", order=1, known_as="CARR"),
    sighting(P1, CHATGPT, DEC_B, RUN_B, "LDI", order=2, known_as="LDI"),
    sighting(P1, CHATGPT, DEC_B, RUN_B, "Xerox", order=3),
    sighting(P1, CHATGPT, DEC_B, RUN_B, "Yelp", order=4, kind=BrandKind.SOURCE),
    sighting(P1, CHATGPT, DEC_C, RUN_C, "LDI", order=1, known_as="LDI"),
    sighting(P1, CHATGPT, DEC_C, RUN_C, "Xerox", order=2),
    sighting(P2, CHATGPT, DEC_B, RUN_B, "Xerox", order=1),
    sighting(P3, CHATGPT, DEC_B, RUN_B, "Flynn's", order=1, known_as="client"),
    sighting(P3, CHATGPT, DEC_B, RUN_B, "Canon", order=2, kind=BrandKind.PRODUCT),
    sighting(P3, CHATGPT, DEC_C, RUN_C, "Flynn's", order=1, known_as="client"),
    sighting(P1, OVERVIEW, DEC_C, RUN_C, "Flynn's", order=1, known_as="client"),
    sighting(P1, OVERVIEW, DEC_C, RUN_C, "CARR", order=2, known_as="CARR"),
    sighting(P1, OVERVIEW, DEC_C, RUN_C, "Xerox", order=2),
    sighting(P1, CHATGPT, NOV, RUN_NOV, "Ricoh", order=1),
]
READ = frozenset(
    {
        key(P1, CHATGPT, DEC_B, RUN_B),
        key(P1, CHATGPT, DEC_C, RUN_C),
        key(P2, CHATGPT, DEC_B, RUN_B),
        key(P2, CHATGPT, DEC_C, RUN_C),
        key(P3, CHATGPT, DEC_B, RUN_B),
        key(P3, CHATGPT, DEC_C, RUN_C),
        key(P1, OVERVIEW, DEC_C, RUN_C),
        key(P1, CHATGPT, NOV, RUN_NOV),
    }
)


def ruling(name: str, status: DecisionStatus, **extra: object) -> BrandDecision:
    return BrandDecision(
        project_id="proj0001",
        brand_key=name.casefold(),
        status=status,
        name=name,
        terms=[name],
        **extra,  # type: ignore[arg-type]
    )


@pytest.fixture
def read(conn: sqlite3.Connection) -> VisibilityOverview:
    return build_overview(conn, CLIENT, enrichment=Enrichment(sightings=SIGHTINGS, read=READ))


def test_nothing_read_means_no_brand_figure_at_all(december: VisibilityOverview) -> None:
    """An unread answer has an unknown number of brands, which is not zero."""
    assert december.discovered_brands == []
    assert december.enrichment.answers_read == 0
    assert december.enrichment.answers_readable == 9
    rows = [*december.performing_prompts, *december.prompt_opportunities]
    assert all(row.brands is None for row in rows)
    assert all(topic.brands is None for topic in december.performing_topics)


def test_coverage_counts_only_answers_in_scope(read: VisibilityOverview) -> None:
    """The November answer was read too; December's page does not claim it."""
    assert (read.enrichment.answers_read, read.enrichment.answers_readable) == (7, 9)
    assert any("7 of 9 answers have been read for brands" in note for note in read.notes)


def test_a_pair_counts_the_distinct_brands_of_its_read_answers(
    read: VisibilityOverview,
) -> None:
    rows = {
        (r.prompt_id, r.engine): r.brands
        for r in [*read.performing_prompts, *read.prompt_opportunities]
    }
    assert rows[(P1, "CHATGPT_SEARCH")] == 3  # CARR, LDI, Xerox; Yelp is a source
    assert rows[(P3, "CHATGPT_SEARCH")] == 2  # the client and Canon
    assert rows[(P1, "GOOGLE_AI_OVERVIEW")] == 3
    assert rows[(P4, "CHATGPT_SEARCH")] is None  # nobody read it
    companies = next(t for t in read.performing_topics if t.topic == "Companies")
    assert companies.brands == 5


def test_a_read_answer_that_names_nobody_counts_as_zero_not_unknown(
    conn: sqlite3.Connection,
) -> None:
    only = build_overview(
        conn,
        CLIENT,
        enrichment=Enrichment(sightings=[], read=frozenset({key(P4, CHATGPT, DEC_B, RUN_B)})),
    )
    row = next(r for r in only.performing_prompts if r.prompt_id == P4)
    assert row.brands == 0
    assert only.enrichment.answers_read == 1
    assert only.discovered_brands == []
    # Every other pair is still unknown.
    assert all(r.brands is None for r in only.performing_prompts if r.prompt_id != P4)


def test_discovered_brands_leave_out_what_is_already_counted(read: VisibilityOverview) -> None:
    """Not the client, not a listed competitor, not a publication, not another month."""
    assert [b.name for b in read.discovered_brands] == ["Xerox", "Canon"]
    assert read.counters.discovered_brands == 2
    xerox, canon = read.discovered_brands
    assert (xerox.answers.hits, xerox.answers.total) == (4, 7)
    assert xerox.answers.rate == pytest.approx(0.5714, abs=1e-4)
    assert (xerox.prompts, xerox.engines) == (2, ["CHATGPT_SEARCH", "GOOGLE_AI_OVERVIEW"])
    # Three of the four answers naming Xerox do not have the client in them.
    assert xerox.absent_answers == 3
    assert xerox.mean_order == 2.0
    assert (xerox.kind, xerox.status) == ("company", "pending")
    assert (canon.kind, canon.answers.hits, canon.absent_answers) == ("product", 1, 0)


def test_a_pending_brand_moves_no_other_figure(
    december: VisibilityOverview, read: VisibilityOverview
) -> None:
    """Until an analyst rules, a discovered brand is a candidate and nothing else."""
    assert read.headline == december.headline
    assert read.counters.prompt_opportunities == december.counters.prompt_opportunities
    assert read.prompt_opportunities[0].rivals == ["CARR", "LDI"]


def test_an_accepted_brand_becomes_a_rival_everywhere(conn: sqlite3.Connection) -> None:
    accepted = build_overview(
        conn,
        CLIENT,
        enrichment=Enrichment(
            sightings=SIGHTINGS, read=READ, decisions=[ruling("Xerox", DecisionStatus.RIVAL)]
        ),
    )
    gaps = {(r.prompt_id, r.engine): r.rivals for r in accepted.prompt_opportunities}
    # P2 on ChatGPT named nobody the project listed; it is an opportunity now.
    assert gaps == {
        (P1, "CHATGPT_SEARCH"): ["CARR", "LDI", "Xerox"],
        (P2, "CHATGPT_SEARCH"): ["Xerox"],
    }
    assert accepted.counters.open_field_pairs == 1
    assert {t.topic for t in accepted.topic_opportunities} == {"Companies", "Basics"}
    assert accepted.discovered_brands[0].status == "rival"
    # The client's own figures do not move when a rival is added.
    assert accepted.headline.visibility.hits == 3


def test_an_ignored_brand_is_not_listed(conn: sqlite3.Connection) -> None:
    quiet = build_overview(
        conn,
        CLIENT,
        enrichment=Enrichment(
            sightings=SIGHTINGS, read=READ, decisions=[ruling("Canon", DecisionStatus.IGNORED)]
        ),
    )
    assert [b.name for b in quiet.discovered_brands] == ["Xerox"]


# Two more sightings, of a second spelling of Xerox:
#
#     P1 ChatGPT, run B   "Xerox Corp" first; the answer already names Xerox third
#     P2 ChatGPT, run C   "Xerox Corp" first; the answer named nobody until now
#
# Folded into Xerox, the brand is in five of the seven answers read, not four,
# and the client is absent from four of them. Its mean first appearance is
# (1 + 2 + 1 + 2 + 1) / 5 = 1.4: the run B answer counts once, at the earlier spelling.
SPELLINGS = [
    *SIGHTINGS,
    sighting(P1, CHATGPT, DEC_B, RUN_B, "Xerox Corp", order=1),
    sighting(P2, CHATGPT, DEC_C, RUN_C, "Xerox Corp", order=1),
]


def brands_with(
    conn: sqlite3.Connection,
    *decisions: BrandDecision,
    sightings: list[BrandSighting] | None = None,
) -> list[VisibilityBrand]:
    overview = build_overview(
        conn,
        CLIENT,
        enrichment=Enrichment(
            sightings=SPELLINGS if sightings is None else sightings,
            read=READ,
            decisions=list(decisions),
        ),
    )
    assert overview.counters.discovered_brands == len(overview.discovered_brands)
    return overview.discovered_brands


def test_two_spellings_nobody_ruled_on_are_two_rows(conn: sqlite3.Connection) -> None:
    """Only an analyst says two names are one company; the page never guesses it."""
    rows = {b.name: b.answers.hits for b in brands_with(conn)}
    assert rows == {"Xerox": 4, "Xerox Corp": 2, "Canon": 1}


def test_a_folded_spelling_is_counted_in_the_brand_it_belongs_to(conn: sqlite3.Connection) -> None:
    """The merged row is the union of the answers, not the brand's own rows alone."""
    xerox, canon = brands_with(
        conn,
        ruling("Xerox", DecisionStatus.RIVAL),
        ruling("Xerox Corp", DecisionStatus.ALIAS, merged_into="xerox"),
    )
    assert (xerox.name, xerox.brand_key, xerox.status) == ("Xerox", "xerox", "rival")
    assert (xerox.answers.hits, xerox.answers.total) == (5, 7)
    assert (xerox.prompts, xerox.engines) == (2, ["CHATGPT_SEARCH", "GOOGLE_AI_OVERVIEW"])
    assert xerox.absent_answers == 4
    assert xerox.mean_order == 1.4
    assert canon.name == "Canon"


def test_a_fold_pools_whether_or_not_the_brand_was_accepted(conn: sqlite3.Connection) -> None:
    rows = brands_with(conn, ruling("Xerox Corp", DecisionStatus.ALIAS, merged_into="xerox"))
    assert [(b.name, b.status, b.answers.hits) for b in rows] == [
        ("Xerox", "pending", 5),
        ("Canon", "pending", 1),
    ]


def test_a_fold_through_another_alias_reaches_the_brand(conn: sqlite3.Connection) -> None:
    """ "Xerox Corp" is "Xerox Ltd", which is Xerox: the answers arrive at Xerox."""
    rows = brands_with(
        conn,
        ruling("Xerox Corp", DecisionStatus.ALIAS, merged_into="xerox ltd"),
        ruling("Xerox Ltd", DecisionStatus.ALIAS, merged_into="xerox"),
    )
    assert [(b.name, b.answers.hits) for b in rows] == [("Xerox", 5), ("Canon", 1)]


def test_rulings_that_point_at_each_other_list_neither_brand(conn: sqlite3.Connection) -> None:
    """A loop of aliases names no brand, and building the page still ends."""
    rows = brands_with(
        conn,
        ruling("Xerox", DecisionStatus.ALIAS, merged_into="xerox corp"),
        ruling("Xerox Corp", DecisionStatus.ALIAS, merged_into="xerox"),
        ruling("Canon", DecisionStatus.ALIAS, merged_into="canon"),
    )
    assert rows == []


@pytest.mark.parametrize("target", ["client", "carr", "CARR", "ldi"])
def test_a_spelling_folded_into_what_is_counted_already_has_no_row(
    conn: sqlite3.Connection, target: str
) -> None:
    """The client and listed rivals are counted by the matcher, never in this table."""
    rows = brands_with(conn, ruling("Xerox", DecisionStatus.ALIAS, merged_into=target))
    assert [b.name for b in rows] == ["Xerox Corp", "Canon"]


def test_a_fold_into_a_listed_rival_the_reader_never_found_has_no_row(
    conn: sqlite3.Connection,
) -> None:
    """No sighting carries the rival's key, so only the ruling says whose name it is."""
    only_xerox = [s for s in SIGHTINGS if s.name == "Xerox"]
    alias = ruling("Xerox", DecisionStatus.ALIAS, merged_into="carr")
    assert brands_with(conn, alias, sightings=only_xerox) == []


def test_a_fold_into_an_ignored_brand_is_ignored_with_it(conn: sqlite3.Connection) -> None:
    rows = brands_with(
        conn,
        ruling("Xerox", DecisionStatus.IGNORED),
        ruling("Xerox Corp", DecisionStatus.ALIAS, merged_into="xerox"),
    )
    assert [b.name for b in rows] == ["Canon"]


def test_a_fold_into_a_name_nobody_found_keeps_the_answers_listed(
    conn: sqlite3.Connection,
) -> None:
    """A mistyped target must not make a brand's answers vanish from the page."""
    rows = brands_with(conn, ruling("Canon", DecisionStatus.ALIAS, merged_into="kanon"))
    kanon = next(b for b in rows if b.brand_key == "kanon")
    assert (kanon.name, kanon.status, kanon.kind, kanon.answers.hits) == (
        "Canon",
        "pending",
        "product",
        1,
    )


def test_a_publication_folded_into_a_company_adds_its_answers(conn: sqlite3.Connection) -> None:
    """Yelp alone is a source and unlisted; ruled a spelling of Canon, it is Canon's answer."""
    rows = brands_with(conn, ruling("Yelp", DecisionStatus.ALIAS, merged_into="canon"))
    canon = next(b for b in rows if b.name == "Canon")
    assert (canon.kind, canon.answers.hits, canon.prompts) == ("product", 2, 2)
    assert "Yelp" not in {b.name for b in rows}


def test_an_alias_of_the_client_counts_as_the_client(conn: sqlite3.Connection) -> None:
    """ "Flynn Office Solutions" is the brand; the stored row never matched it."""
    alias = ruling("Flynn Office Solutions", DecisionStatus.ALIAS, merged_into="client")
    folded = build_overview(conn, CLIENT, enrichment=Enrichment(decisions=[alias]))
    assert folded.headline.visibility.hits == 4
    assert folded.scope.recovered_mentions == 2
    row = next(r for r in folded.performing_prompts if r.prompt_id == P4)
    assert row.mentioned_answers == 1


def test_a_brand_inside_a_link_address_is_not_a_mention(tmp_path: Path) -> None:
    store = TimeSeriesDB(tmp_path / "url.sqlite")
    add_prompt(store, P1, "best copier leasing companies", "Companies")
    record_run(store, RUN_B, DEC_B)
    store.record_samples(
        P1,
        [
            answer(
                P1,
                CHATGPT,
                DEC_B,
                "Compare vendors here: https://www.flynns.com/printers and "
                "[this guide](https://flynns.com/guide).",
                ("https://www.flynns.com/printers",),
                stored=_UNSET,
            )
        ],
        RUN_B,
    )
    with closing(connect(store.path)) as connection:
        overview = build_overview(connection, CLIENT)
    assert overview.headline.visibility.hits == 0
    assert overview.headline.citations.hits == 1
    assert overview.headline.cited_without_mention == 1


def test_the_loader_reads_what_a_pass_stored(tmp_path: Path) -> None:
    store = seed(tmp_path / "load.sqlite")
    research = ResearchStore(store.path)

    def scan(prompt_id: str, at: datetime, run_id: str, status: ScanStatus) -> BrandScan:
        return BrandScan(
            prompt_id=prompt_id,
            run_id=run_id,
            engine=CHATGPT,
            captured_at=at,
            text_sha1="0" * 40,
            status=status,
            model="test-judge",
            rubric_version="test.1",
        )

    research.record(
        DiscoveryResult(
            scans=[
                scan(P1, DEC_B, RUN_B, ScanStatus.OK),
                scan(P2, DEC_C, RUN_C, ScanStatus.EMPTY),
                # A reading that failed is not a reading.
                scan(P4, DEC_B, RUN_B, ScanStatus.UNSCORED),
            ],
            sightings=[sighting(P1, CHATGPT, DEC_B, RUN_B, "Xerox")],
        )
    )
    research.decide(ruling("Xerox", DecisionStatus.RIVAL))
    research.decide(
        ruling("Canon", DecisionStatus.RIVAL).model_copy(update={"project_id": "other-project"})
    )
    with closing(connect(store.path)) as connection:
        mine = load_enrichment(connection, research, project_id="proj0001", lob=LOB)
        nobody = load_enrichment(connection, research, project_id="proj0001", lob="No such market")
        overview = build_overview(connection, CLIENT, enrichment=mine)
    assert mine.read == {key(P1, CHATGPT, DEC_B, RUN_B), key(P2, CHATGPT, DEC_C, RUN_C)}
    assert [s.name for s in mine.sightings] == ["Xerox"]
    assert [d.brand_key for d in mine.decisions] == ["xerox"]
    assert nobody == Enrichment()
    assert overview.enrichment.answers_read == 2
    assert overview.discovered_brands[0].status == "rival"


# -- search volume, AI-adjusted volume and audience (phase 3) ---------------------
#
# Every seeded prompt is its own keyword, so it is a search query: the AI
# Overview ratio is 1.00 and ChatGPT's is 0.115. With 1,000 searches on P1 and
# 400 on P2:
#
#     pair          AI-adjusted    answers naming the brand    audience
#     P1 ChatGPT    115            0 of 2                      0
#     P1 Overview   1,000          1 of 1                      1,000
#     P2 ChatGPT    46             0 of 2                      0
#     P2 Overview   400            0 of 1                      0

FETCHED = datetime(2026, 12, 20, 8, tzinfo=UTC)
OLDER = datetime(2026, 12, 2, 8, tzinfo=UTC)
K1, K2 = "best copier leasing companies", "what is copier leasing"
K3, K4 = "is flynn's a good copier company", "copier lease tax rules"


def volume(keyword: str, searches: int | None, at: datetime = FETCHED) -> KeywordVolume:
    """A stored lookup; `None` is the vendor answering that it has no data."""
    return KeywordVolume(
        keyword=keyword,
        database="us",
        status=LookupOutcome.NO_DATA if searches is None else LookupOutcome.OK,
        search_volume=searches or 0,
        fetched_at=at,
    )


def visits(domain: str, monthly: int | None, at: datetime = FETCHED) -> DomainTraffic:
    return DomainTraffic(
        domain=domain,
        database="us",
        status=LookupOutcome.NO_DATA if monthly is None else LookupOutcome.OK,
        organic_traffic=monthly or 0,
        organic_keywords=(monthly or 0) // 4,
        fetched_at=at,
    )


def on_file(*rows: KeywordVolume) -> dict[str, KeywordVolume]:
    return {row.keyword: row for row in rows}


# P1 and P2 have a volume, P3 was looked up and has none, P4 was never asked.
VOLUMES = on_file(volume(K1, 1000), volume(K2, 400, OLDER), volume(K3, None))


@pytest.fixture
def priced(conn: sqlite3.Connection) -> VisibilityOverview:
    return build_overview(conn, CLIENT, enrichment=Enrichment(volumes=VOLUMES, database="us"))


def pair(overview: VisibilityOverview, prompt_id: str, engine: Engine):
    rows = [*overview.performing_prompts, *overview.prompt_opportunities]
    return next(r for r in rows if r.prompt_id == prompt_id and r.engine == engine.value)


def test_nothing_looked_up_means_no_volume_figure_at_all(december: VisibilityOverview) -> None:
    head = december.headline
    assert (head.search_volume, head.ai_volume, head.audience) == (None, None, None)
    assert head.volume_keywords == 0
    assert all(p.ai_volume is None and p.audience is None for p in december.platforms)
    rows = [*december.performing_prompts, *december.prompt_opportunities]
    assert {r.volume_status for r in rows} == {"not_looked_up"}
    assert all(r.search_volume is None and r.ai_volume is None for r in rows)
    assert all(
        t.search_volume is None and t.volume_prompts == 0 for t in december.performing_topics
    )
    assert december.enrichment.volume_pending == 4
    assert not any("AI-adjusted volume" in note for note in december.notes)


def test_a_pair_carries_its_keywords_volume_and_the_platforms_ratio(
    priced: VisibilityOverview,
) -> None:
    chatgpt, overview = pair(priced, P1, CHATGPT), pair(priced, P1, OVERVIEW)
    assert (chatgpt.search_volume, chatgpt.ai_volume) == (1000, 115)
    assert (overview.search_volume, overview.ai_volume) == (1000, 1000)
    assert (chatgpt.volume_keyword, chatgpt.volume_source) == (K1, "prompt")
    assert (chatgpt.volume_status, chatgpt.volume_shared) == ("known", 1)


def test_no_data_and_never_asked_are_different_answers(priced: VisibilityOverview) -> None:
    asked, unasked = pair(priced, P3, CHATGPT), pair(priced, P4, CHATGPT)
    assert (asked.volume_status, asked.search_volume, asked.ai_volume) == ("no_data", None, None)
    assert (unasked.volume_status, unasked.search_volume) == ("not_looked_up", None)
    assert (asked.volume_shared, unasked.volume_shared) == (0, 0)
    coverage = priced.enrichment
    assert (coverage.volume_known, coverage.volume_no_data, coverage.volume_pending) == (2, 1, 1)
    assert coverage.database == "us"
    # The oldest figure in use dates the page, not the newest.
    assert coverage.volume_as_of == OLDER
    assert any("on file for 2 of 4 prompts" in note for note in priced.notes)


def test_the_headline_sums_demand_and_weights_audience_by_the_mention_rate(
    priced: VisibilityOverview,
) -> None:
    head = priced.headline
    assert (head.search_volume, head.volume_keywords) == (1400, 2)
    assert head.ai_volume == 115 + 1000 + 46 + 400
    assert head.audience == 1000
    assert any("AI-adjusted volume is a model" in note for note in priced.notes)


def test_each_platform_carries_its_own_demand(priced: VisibilityOverview) -> None:
    by_engine = {p.engine: p for p in priced.platforms}
    assert (by_engine["CHATGPT_SEARCH"].ai_volume, by_engine["CHATGPT_SEARCH"].audience) == (161, 0)
    assert by_engine["GOOGLE_AI_OVERVIEW"].ai_volume == 1400
    assert by_engine["GOOGLE_AI_OVERVIEW"].audience == 1000
    assert sum(p.ai_volume or 0 for p in priced.platforms) == priced.headline.ai_volume


# With Xerox configured, "Basics" holds a rival and so appears in a topic table.
RIVALLED = CLIENT.model_copy(
    update={
        "competitor_names": ["CARR", "LDI", "Xerox"],
        "competitor_domains": ["carrxerox.com", "myldi.com", "xerox.com"],
    }
)


def test_a_topic_sums_only_the_prompts_that_have_a_volume(conn: sqlite3.Connection) -> None:
    priced = build_overview(conn, RIVALLED, enrichment=Enrichment(volumes=VOLUMES))
    topics = {t.topic: t for t in [*priced.performing_topics, *priced.topic_opportunities]}
    companies, basics = topics["Companies"], topics["Basics"]
    assert (companies.search_volume, companies.ai_volume, companies.audience) == (1000, 1115, 1000)
    assert (basics.search_volume, basics.ai_volume, basics.audience) == (400, 446, 0)
    assert (companies.volume_prompts, basics.volume_prompts) == (1, 1)
    # Each section has its own keyword: nothing is in two totals.
    assert (companies.volume_keywords, companies.shared_keywords) == (1, 0)
    assert (basics.volume_keywords, basics.shared_keywords) == (1, 0)


def test_the_engine_filter_narrows_demand_too(conn: sqlite3.Connection) -> None:
    only = build_overview(
        conn, CLIENT, engines=["CHATGPT_SEARCH"], enrichment=Enrichment(volumes=VOLUMES)
    )
    assert (only.headline.search_volume, only.headline.ai_volume, only.headline.audience) == (
        1400,
        161,
        0,
    )


def shared_market(path: Path) -> sqlite3.Connection:
    """The seeded market, imported the way a client's question list is: one core keyword."""
    store = seed(path)
    connection = connect(store.path)
    connection.execute("UPDATE prompts SET core_keyword = 'Copier Leasing'")
    connection.commit()
    return connection


def test_a_keyword_fifty_prompts_share_is_counted_once(tmp_path: Path) -> None:
    # No prompt's own text has a volume; all four fall back to the keyword they
    # were imported under. Its 5,000 searches are one market's demand, not four.
    nothing = [volume(k, None) for k in (K1, K2, K3, K4)]
    with closing(shared_market(tmp_path / "shared.sqlite")) as connection:
        shared = build_overview(
            connection,
            RIVALLED,
            enrichment=Enrichment(volumes=on_file(*nothing, volume("copier leasing", 5000))),
        )
    head = shared.headline
    assert (head.search_volume, head.volume_keywords) == (5000, 1)
    # A question is not a search query, so the prompt ratios apply: ChatGPT
    # 0.115 and the AI Overview 0.20, the keyword once on each platform.
    assert head.ai_volume == 575 + 1000
    # ChatGPT names the brand in 2 of its 8 answers, the Overview in 1 of 2.
    assert head.audience == round(575 * 2 / 8 + 1000 * 1 / 2)

    row = pair(shared, P1, CHATGPT)
    assert (row.volume_keyword, row.volume_source, row.volume_shared) == (
        "copier leasing",
        "seed",
        4,
    )
    assert (row.search_volume, row.ai_volume) == (5000, 575)
    topics = {t.topic: t for t in [*shared.performing_topics, *shared.topic_opportunities]}
    assert topics["Companies"].search_volume == topics["Basics"].search_volume == 5000
    # Both sections say the one keyword behind their figure is also in the other's.
    assert (topics["Companies"].volume_keywords, topics["Companies"].shared_keywords) == (1, 1)
    assert (topics["Basics"].volume_keywords, topics["Basics"].shared_keywords) == (1, 1)
    assert topics["Companies"].audience == round(575 * 2 / 4 + 1000 * 1 / 1)
    assert topics["Basics"].audience == 0
    assert shared.enrichment.shared_volume_prompts == 4
    assert any("counted once in every total" in note for note in shared.notes)


def test_the_seed_keyword_waits_until_the_prompts_own_text_has_been_asked(
    tmp_path: Path,
) -> None:
    with closing(shared_market(tmp_path / "wait.sqlite")) as connection:
        waiting = build_overview(
            connection,
            CLIENT,
            enrichment=Enrichment(
                volumes=on_file(volume("copier leasing", 5000), volume(K1, None))
            ),
        )
    # Only P1's own text has been ruled out; the other three are still unasked.
    assert pair(waiting, P1, CHATGPT).volume_source == "seed"
    assert pair(waiting, P4, CHATGPT).volume_status == "not_looked_up"
    assert pair(waiting, P4, CHATGPT).search_volume is None
    assert (waiting.enrichment.volume_known, waiting.enrichment.volume_pending) == (1, 3)
    assert waiting.headline.search_volume == 5000
    assert waiting.enrichment.shared_volume_prompts == 0


def test_a_volume_the_pipeline_stored_needs_no_pass(tmp_path: Path) -> None:
    store = seed(tmp_path / "pipeline.sqlite")
    add_prompt(store, P1, PROMPTS[P1][0], "Companies", SearchIntent.COMMERCIAL, volume=2000)
    with closing(connect(store.path)) as connection:
        stored = build_overview(connection, CLIENT)
    row = pair(stored, P1, CHATGPT)
    assert (row.search_volume, row.ai_volume, row.volume_source) == (2000, 230, "pipeline")
    assert (stored.headline.search_volume, stored.headline.ai_volume) == (2000, 230 + 2000)
    # Nothing was fetched, so there is no fetch date to show.
    assert stored.enrichment.volume_as_of is None


def test_an_analysts_keyword_replaces_every_automatic_rule(conn: sqlite3.Connection) -> None:
    mapped = build_overview(
        conn,
        CLIENT,
        enrichment=Enrichment(
            volumes=on_file(volume(K4, 90), volume("copier lease tax", 320)),
            keyword_map={P4: "Copier lease tax"},
        ),
    )
    row = pair(mapped, P4, CHATGPT)
    assert (row.volume_keyword, row.volume_source) == ("copier lease tax", "mapped")
    # The prompt is no longer its own keyword, so it is read as a question.
    assert (row.search_volume, row.ai_volume) == (320, 37)

    unasked = build_overview(
        conn,
        CLIENT,
        enrichment=Enrichment(volumes=on_file(volume(K4, 90)), keyword_map={P4: "x y"}),
    )
    assert pair(unasked, P4, CHATGPT).volume_status == "not_looked_up"
    assert pair(unasked, P4, CHATGPT).search_volume is None


def test_volume_moves_no_rate(december: VisibilityOverview, priced: VisibilityOverview) -> None:
    assert priced.headline.visibility == december.headline.visibility
    assert priced.headline.citations == december.headline.citations
    assert priced.counters == december.counters


# -- organic traffic of cited domains (phase 3) -----------------------------------


@pytest.fixture
def trafficked(conn: sqlite3.Connection) -> VisibilityOverview:
    traffic = {
        row.domain: row
        for row in (
            visits("flynns.com", 1200),
            visits("irs.gov", None, OLDER),
            visits("never-cited.com", 99, datetime(2020, 1, 1, tzinfo=UTC)),
        )
    }
    return build_overview(conn, CLIENT, enrichment=Enrichment(traffic=traffic, database="us"))


def test_a_source_shows_traffic_no_data_or_nothing_asked(trafficked: VisibilityOverview) -> None:
    beside = {r.domain: r for r in trafficked.cited_sources}
    absent = {r.domain: r for r in trafficked.source_opportunities}
    own = beside["flynns.com"]
    assert (own.traffic_status, own.organic_traffic, own.organic_keywords) == ("known", 1200, 300)
    assert (beside["yelp.com"].traffic_status, beside["yelp.com"].organic_traffic) == (
        "not_looked_up",
        None,
    )
    assert (absent["irs.gov"].traffic_status, absent["irs.gov"].organic_traffic) == (
        "no_data",
        None,
    )
    assert absent["myldi.com"].traffic_status == "not_looked_up"


def test_traffic_coverage_counts_the_cited_domains_only(trafficked: VisibilityOverview) -> None:
    coverage = trafficked.enrichment
    assert (coverage.traffic_known, coverage.traffic_no_data, coverage.traffic_pending) == (1, 1, 3)
    # A stored row for a domain this scope never cites does not date the page.
    assert coverage.traffic_as_of == OLDER


def test_traffic_never_reorders_a_table(
    december: VisibilityOverview, trafficked: VisibilityOverview
) -> None:
    assert [r.domain for r in trafficked.cited_sources] == [
        r.domain for r in december.cited_sources
    ]
    assert [r.domain for r in trafficked.source_opportunities] == [
        r.domain for r in december.source_opportunities
    ]


def test_the_loader_reads_volumes_and_traffic_for_the_projects_market(tmp_path: Path) -> None:
    store = seed(tmp_path / "vendor.sqlite")
    research = ResearchStore(store.path)
    vendor = EnrichmentStore(store.path)
    vendor.save_volume(volume(K1, 1000))
    vendor.save_volume(volume(K1, 310).model_copy(update={"database": "ca"}))
    vendor.save_volume(volume("a keyword of another market", 7))
    vendor.save_volume(volume("copier lease tax", 320))
    vendor.save_traffic(visits("flynns.com", 1200))
    vendor.map_keyword(PromptKeyword(prompt_id=P4, keyword="copier lease tax", decided_at=FETCHED))

    def load(connection: sqlite3.Connection, **extra: object) -> Enrichment:
        return load_enrichment(connection, research, project_id="proj0001", lob=LOB, **extra)

    with closing(connect(store.path)) as connection:
        us = load(connection, vendor=vendor, database="us")
        canada = load(connection, vendor=vendor, database="ca")
        unwired = load(connection)
        overview = build_overview(connection, CLIENT, enrichment=us)

    assert set(us.volumes) == {K1, "copier lease tax"}
    assert us.keyword_map == {P4: "copier lease tax"}
    assert set(us.traffic) == {"flynns.com"}
    # Another market's figures are not this project's.
    assert {k: v.search_volume for k, v in canada.volumes.items()} == {K1: 310}
    assert canada.traffic == {}
    assert (unwired.volumes, unwired.traffic, unwired.database) == ({}, {}, "")
    assert overview.headline.search_volume == 1320
    assert pair(overview, P4, CHATGPT).volume_source == "mapped"
    assert overview.enrichment.database == "us"


def test_a_section_in_neither_topic_table_is_counted_and_named(
    december: VisibilityOverview, conn: sqlite3.Connection
) -> None:
    # "Basics": nobody names the brand there and no configured rival appears.
    shown = {t.topic for t in [*december.performing_topics, *december.topic_opportunities]}
    assert shown == {"Companies"}
    assert december.counters.open_field_topics == 1
    assert any("neither topic table: Basics." in note for note in december.notes)

    rivalled = build_overview(conn, RIVALLED)
    assert rivalled.counters.open_field_topics == 0
    assert not any("neither topic table" in note for note in rivalled.notes)


def test_a_traffic_pass_asks_about_the_most_cited_domains_first(
    december: VisibilityOverview,
) -> None:
    # Beside the brand: flynns.com 2, then carrxerox.com and yelp.com 1 each.
    # Only where it is absent: irs.gov 2, myldi.com 1. Ties go to the first table.
    assert top_cited_domains(december, 50) == [
        "flynns.com",
        "irs.gov",
        "carrxerox.com",
        "yelp.com",
        "myldi.com",
    ]
    assert top_cited_domains(december, 2) == ["flynns.com", "irs.gov"]
    assert top_cited_domains(december, 0) == []
    assert top_cited_domains(december, -3) == []


def test_a_host_that_is_not_a_domain_is_never_looked_up(december: VisibilityOverview) -> None:
    odd = december.model_copy(deep=True)
    for row, host in zip(odd.cited_sources, ("192.168.0.1", "localhost", "a..b"), strict=False):
        row.domain = host
    assert top_cited_domains(odd, 50) == ["irs.gov", "myldi.com"]
