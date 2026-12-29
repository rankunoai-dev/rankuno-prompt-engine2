"""The kinds of page cited, by who owns the page (ADR 0037).

One run of a small market, every figure worked out by hand. `Acme` is the
client, `Rival` a configured competitor with a domain, `Northwind Labs` a brand
an analyst accepted, which has a name and no domain on file.

    answer  page                                    owner           kind
    A1      acme.com/products/widget  (linked twice) client          product
            rival.com/blog/why-rival                Rival           blog
            g2.com/categories/widgets               third party     review site
            mag.example.com/a  "10 Best Widgets"    third party     listicle
    A2      acme.com/products/widget                client          product
            northwindlabs.com/pricing               Northwind Labs  product
            unknown.example.org/widget-thoughts     third party     (none)
    A3      google.com/url -> acme.com/blog/post    client          blog
            google.com/maps/place/Acme              third party     map
            unknown.example.org/widget-thoughts     third party     (none)
    A4      no links

Ten citations over eight pages in three answers.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src.core.sqlite import connect
from src.integrations.schemas import Citation, Engine
from src.modules.enrichment.schemas import PageReading, ReadingStatus
from src.modules.enrichment.store import EnrichmentStore
from src.modules.prompt_tracking.schemas import (
    AnswerSample,
    ClientProfile,
    DecisionStage,
    MasterPromptRecord,
    PromptType,
    SearchIntent,
    TrackerRunSummary,
    Verdict,
)
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB
from src.modules.reporting.visibility import (
    UNCLASSIFIED,
    Enrichment,
    VisibilityCitationMix,
    VisibilityOverview,
    build_overview,
    unfiled_pages,
)
from src.modules.reporting.visibility_inputs import load_enrichment
from src.modules.research.schemas import BrandDecision, DecisionStatus
from src.modules.research.store import ResearchStore

LOB = "Widgets"
CLIENT = ClientProfile(
    brand_name="Acme",
    domains=["acme.com"],
    competitor_domains=["rival.com"],
    competitor_names=["Rival"],
    lob=LOB,
    seed_keywords=["widgets"],
)
RUN = "run-dec001"
AT = datetime(2026, 12, 10, 9, tzinfo=UTC)
ENGINE = Engine.CHATGPT_SEARCH
P1, P2, P3 = "pr-widget1", "pr-widget2", "pr-widget3"

WIDGET = "https://acme.com/products/widget"
UNKNOWN = "https://unknown.example.org/widget-thoughts"
UNKNOWN_KEY = "unknown.example.org/widget-thoughts"
WRAPPED = "https://www.google.com/url?sa=t&url=https%3A%2F%2Facme.com%2Fblog%2Fpost&usg=x"

NORTHWIND = BrandDecision(
    project_id="proj0001",
    brand_key="northwind labs",
    status=DecisionStatus.RIVAL,
    name="Northwind Labs",
    terms=["Northwind Labs"],
)


def cite(*links: tuple[str, str]) -> list[Citation]:
    """Stored links as a connector writes them: the link's own host, wrapper or not."""
    return [
        Citation(
            url=url, domain=url.split("/")[2].removeprefix("www."), title=title or None, position=i
        )
        for i, (url, title) in enumerate(links, start=1)
    ]


def answer(prompt_id: str, seconds: int, text: str, *links: tuple[str, str]) -> AnswerSample:
    return AnswerSample(
        prompt_id=prompt_id,
        engine=ENGINE,
        model="test-model",
        captured_at=AT + timedelta(seconds=seconds),
        web_triggered=True,
        client_cited=any("acme.com" in url for url, _ in links),
        cited_domains=[],
        answer_excerpt=text,
        answer_text=text,
        citation_links=cite(*links),
        mention_detected=False,
        mentions=[],
    )


ANSWERS = {
    P1: [
        answer(
            P1,
            1,
            "Several vendors sell widgets.",
            (WIDGET, "Widget | Acme"),
            (WIDGET + "?utm_source=chatgpt.com", "Widget | Acme"),
            ("https://rival.com/blog/why-rival", "Why Rival"),
            ("https://www.g2.com/categories/widgets", "Best Widgets"),
            ("https://mag.example.com/a", "10 Best Widgets"),
        ),
        answer(
            P1,
            2,
            "A widget is a small part.",
            (WIDGET, ""),
            ("https://northwindlabs.com/pricing", "Pricing"),
            (UNKNOWN, "Thoughts"),
        ),
    ],
    P2: [
        answer(
            P2,
            3,
            "Widgets are sold nearby.",
            (WRAPPED, "A post"),
            ("https://www.google.com/maps/place/Acme+Widgets/@40.7,-74.0,17z", "Acme Widgets"),
            (UNKNOWN, "Thoughts"),
        )
    ],
    P3: [answer(P3, 4, "Nothing to link.")],
}


def market(path: Path, answers: dict[str, list[AnswerSample]]) -> sqlite3.Connection:
    store = TimeSeriesDB(path)
    for prompt_id in answers:
        store.upsert_prompt(
            MasterPromptRecord(
                prompt_id=prompt_id,
                lob=LOB,
                subtopic="Widgets",
                core_keyword=prompt_id,
                search_volume=0,
                prompt_text=f"about widgets {prompt_id}",
                search_intent=SearchIntent.INFORMATIONAL,
                decision_stage=DecisionStage.CONSIDERATION,
                prompt_type=PromptType.NON_BRANDED,
                web_triggers=True,
                verdict=Verdict.KEEP,
                verdict_reason="imported",
            ),
            CLIENT.brand_name,
        )
    store.record_run(
        TrackerRunSummary(
            run_id=RUN,
            lob=LOB,
            brand_name=CLIENT.brand_name,
            started_at=AT,
            finished_at=AT + timedelta(minutes=5),
            prompts_selected=len(answers),
            engine_calls=4,
            failed_engine_calls=0,
            candidates_generated=0,
            candidates_kept=0,
            estimated_cost_usd=0.0,
            semrush_units=0,
        )
    )
    for prompt_id, samples in answers.items():
        store.record_samples(prompt_id, samples, RUN)
    return connect(store.path)


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = market(tmp_path / "mix.sqlite", ANSWERS)
    yield connection
    connection.close()


@pytest.fixture
def overview(conn: sqlite3.Connection) -> VisibilityOverview:
    return build_overview(conn, CLIENT, enrichment=Enrichment(decisions=[NORTHWIND]))


def row(overview: VisibilityOverview, name: str) -> VisibilityCitationMix:
    return next(r for r in overview.citation_mix if r.name == name)


def kinds(mix: VisibilityCitationMix) -> dict[str, int]:
    return {t.page_type: t.citations for t in mix.types}


# -- counting ------------------------------------------------------------------


def test_every_citation_has_one_owner_and_the_owners_add_up(overview: VisibilityOverview) -> None:
    mix = overview.citation_mix
    assert [(r.owner, r.name, r.citations) for r in mix] == [
        ("all", "All citations", 10),
        ("client", "Acme", 3),
        ("competitor", "Northwind Labs", 1),
        ("competitor", "Rival", 1),
        ("third_party", "Third parties", 5),
    ]
    assert sum(r.citations for r in mix[1:]) == mix[0].citations
    assert (mix[0].pages, mix[0].answers) == (8, 3)


def test_a_page_linked_twice_in_one_answer_is_one_citation(overview: VisibilityOverview) -> None:
    own = row(overview, "Acme")
    # The widget page: once in A1 (two links, one with a tracking tag), once in A2.
    assert kinds(own) == {"product_service": 2, "blog_article": 1}
    assert (own.pages, own.answers) == (2, 3)


def test_shares_are_over_all_of_the_owners_citations(overview: VisibilityOverview) -> None:
    everything = row(overview, "All citations")
    assert {t.page_type: t.share for t in everything.types} == {
        "product_service": 0.3,
        "blog_article": 0.2,
        "listicle": 0.1,
        "map_listing": 0.1,
        "review_directory": 0.1,
        UNCLASSIFIED: 0.2,
    }
    for mix in overview.citation_mix:
        assert sum(t.share for t in mix.types) == pytest.approx(1.0, abs=1e-3)
        assert sum(t.citations for t in mix.types) == mix.citations


def test_kinds_run_most_cited_first_with_the_unfiled_last(overview: VisibilityOverview) -> None:
    everything = row(overview, "All citations")
    assert [t.label for t in everything.types] == [
        "Product / service page",
        "Blog / article",
        # One citation each: by name.
        "Listicle / comparison",
        "Map / business listing",
        "Review site / directory",
        # Two citations, and still last: it is not a kind of page.
        "Not classified",
    ]


def test_a_kind_names_its_most_cited_pages(overview: VisibilityOverview) -> None:
    everything = row(overview, "All citations")
    product = next(t for t in everything.types if t.page_type == "product_service")
    assert product.pages == 2
    assert product.examples == ["acme.com/products/widget", "northwindlabs.com/pricing"]


# -- who owns a page ------------------------------------------------------------


def test_a_wrapped_link_is_filed_under_the_page_it_leads_to(overview: VisibilityOverview) -> None:
    # Stored under google.com; it is the client's blog post.
    assert "acme.com/blog/post" in {page.url for page in overview.cited_pages}
    assert kinds(row(overview, "Acme"))["blog_article"] == 1
    third = row(overview, "Third parties")
    assert kinds(third) == {
        "review_directory": 1,
        "listicle": 1,
        "map_listing": 1,
        UNCLASSIFIED: 2,
    }


def test_an_accepted_brand_owns_the_site_named_after_it(conn: sqlite3.Connection) -> None:
    before = build_overview(conn, CLIENT)
    assert [r.name for r in before.citation_mix if r.owner == "competitor"] == ["Rival"]
    assert row(before, "Third parties").citations == 6

    after = build_overview(conn, CLIENT, enrichment=Enrichment(decisions=[NORTHWIND]))
    assert kinds(row(after, "Northwind Labs")) == {"product_service": 1}
    assert row(after, "Third parties").citations == 5
    # The client's own figures do not move.
    assert after.headline.citations.hits == before.headline.citations.hits == 3


def test_a_site_named_after_an_accepted_brand_makes_the_rival_present(
    conn: sqlite3.Connection,
) -> None:
    # A2 names nobody and links the brand's site. Add an answer like it without the client.
    lone = {
        P1: [answer(P1, 1, "A widget is a small part.", ("https://northwindlabs.com/pricing", ""))]
    }
    solo = market(
        Path(conn.execute("PRAGMA database_list").fetchone()[2]).with_name("solo.sqlite"), lone
    )
    try:
        without = build_overview(solo, CLIENT)
        assert (without.counters.prompt_opportunities, without.counters.open_field_pairs) == (0, 1)
        accepted = build_overview(solo, CLIENT, enrichment=Enrichment(decisions=[NORTHWIND]))
        assert (accepted.counters.prompt_opportunities, accepted.counters.open_field_pairs) == (
            1,
            0,
        )
        assert accepted.prompt_opportunities[0].rivals == ["Northwind Labs"]
        # ...and the source table files the site as a competitor's, as a listed domain is.
        assert [(s.domain, s.kind) for s in without.source_opportunities] == [
            ("northwindlabs.com", "other")
        ]
        assert [(s.domain, s.kind) for s in accepted.source_opportunities] == [
            ("northwindlabs.com", "competitor")
        ]
    finally:
        solo.close()


@pytest.mark.parametrize(
    ("name", "site"),
    [
        # Too short to trust as a site's name: `zed.com` could be anybody's.
        ("Zed", "https://zed.com/pricing"),
        # The name must be the whole site name, not the start of it.
        ("Northwind", "https://northwindlabs.com/pricing"),
        # A brand's page on somebody else's platform is that platform's.
        ("Northwind Labs", "https://northwindlabs.substack.com/p/pricing"),
    ],
)
def test_a_site_is_a_rivals_only_when_its_name_is_the_rivals_name(
    tmp_path: Path, name: str, site: str
) -> None:
    decision = NORTHWIND.model_copy(
        update={"brand_key": name.casefold(), "name": name, "terms": [name]}
    )
    db = market(tmp_path / "one.sqlite", {P1: [answer(P1, 1, "Widgets.", (site, ""))]})
    try:
        mix = build_overview(db, CLIENT, enrichment=Enrichment(decisions=[decision])).citation_mix
    finally:
        db.close()
    assert [(r.owner, r.citations) for r in mix] == [("all", 1), ("third_party", 1)]


def test_the_clients_own_site_is_never_handed_to_a_rival(tmp_path: Path) -> None:
    # An analyst accepted a brand whose name, run together, is the client's own domain name.
    twin = NORTHWIND.model_copy(
        update={"brand_key": "acme widgets", "name": "Acme Widgets", "terms": ["Acme Widgets"]}
    )
    client = CLIENT.model_copy(update={"domains": ["acmewidgets.com"]})
    db = market(
        tmp_path / "twin.sqlite",
        {P1: [answer(P1, 1, "Widgets.", ("https://acmewidgets.com/products/a", ""))]},
    )
    try:
        mix = build_overview(db, client, enrichment=Enrichment(decisions=[twin])).citation_mix
    finally:
        db.close()
    assert [(r.owner, r.citations) for r in mix] == [("all", 1), ("client", 1)]


# -- the two readers --------------------------------------------------------------


def test_coverage_says_which_reader_filed_each_page(overview: VisibilityOverview) -> None:
    coverage = overview.enrichment
    assert (
        coverage.pages_cited,
        coverage.pages_by_rule,
        coverage.pages_by_reader,
        coverage.pages_unclassified,
    ) == (8, 7, 0, 1)


def test_a_stored_reading_fills_in_only_where_the_rules_have_no_answer(
    conn: sqlite3.Connection,
) -> None:
    stored = {UNKNOWN_KEY: "blog_article", "acme.com/products/widget": "news"}
    read = build_overview(conn, CLIENT, enrichment=Enrichment(page_types=stored))
    everything = row(read, "All citations")
    assert UNCLASSIFIED not in kinds(everything)
    assert kinds(everything)["blog_article"] == 4
    # The address says product page; a stored reading does not overrule it.
    assert kinds(row(read, "Acme")) == {"product_service": 2, "blog_article": 1}
    coverage = read.enrichment
    assert (coverage.pages_by_rule, coverage.pages_by_reader, coverage.pages_unclassified) == (
        7,
        1,
        0,
    )


@pytest.mark.parametrize("value", ["", "nonsense", "UNCLASSIFIED", "Blog / article"])
def test_a_stored_value_this_build_does_not_know_is_not_shown(
    conn: sqlite3.Connection, value: str
) -> None:
    read = build_overview(conn, CLIENT, enrichment=Enrichment(page_types={UNKNOWN_KEY: value}))
    assert kinds(row(read, "All citations"))[UNCLASSIFIED] == 2
    assert read.enrichment.pages_by_reader == 0


def test_one_page_takes_one_title_so_two_answers_cannot_file_it_two_ways(tmp_path: Path) -> None:
    page = "https://mag.example.com/a"
    db = market(
        tmp_path / "titles.sqlite",
        {
            P1: [
                answer(P1, 1, "Widgets.", (page, "")),
                answer(P1, 2, "More widgets.", (page, "10 Best Widgets of 2026")),
                answer(P1, 3, "Widgets again.", (page, "Widgets")),
            ]
        },
    )
    try:
        mix = build_overview(db, CLIENT, collapse_identical=False).citation_mix
    finally:
        db.close()
    assert kinds(mix[0]) == {"listicle": 3}
    assert mix[0].pages == 1


def test_the_clients_pages_carry_their_kind(overview: VisibilityOverview) -> None:
    assert {page.url: page.page_type for page in overview.cited_pages} == {
        "acme.com/products/widget": "product_service",
        "acme.com/blog/post": "blog_article",
    }


# -- what the reader is told ------------------------------------------------------


def test_a_tenth_of_citations_unfiled_is_said_out_loud(overview: VisibilityOverview) -> None:
    note = next(n for n in overview.notes if "not classified" in n)
    assert note.startswith("2 of 10 citations (1 pages)")


def test_nothing_is_said_when_the_rules_file_nearly_everything(conn: sqlite3.Connection) -> None:
    read = build_overview(
        conn, CLIENT, enrichment=Enrichment(page_types={UNKNOWN_KEY: "blog_article"})
    )
    assert not [n for n in read.notes if "not classified" in n]


def test_answers_without_a_link_give_no_mix_and_no_note(tmp_path: Path) -> None:
    db = market(tmp_path / "bare.sqlite", {P3: [answer(P3, 1, "Nothing to link.")]})
    try:
        bare = build_overview(db, CLIENT)
    finally:
        db.close()
    assert bare.citation_mix == []
    assert bare.enrichment.pages_cited == 0
    assert not [n for n in bare.notes if "not classified" in n]


def test_a_malformed_stored_link_is_skipped_not_fatal(conn: sqlite3.Connection) -> None:
    conn.execute(
        "UPDATE answer_samples SET citation_links = ? WHERE prompt_id = ?",
        (
            '[{"url": "https://acme.com/products/widget", "title": 7}, "junk", {"title": "x"}, 3]',
            P3,
        ),
    )
    conn.commit()
    read = build_overview(conn, CLIENT)
    # P3's answer now cites the widget page: one more citation, same page.
    assert row(read, "Acme").citations == 4
    assert row(read, "All citations").pages == 8


# -- the page reader's work list, and what it stored coming back ---------------------


def test_the_work_list_is_the_pages_the_rules_cannot_file_most_cited_first(
    tmp_path: Path,
) -> None:
    answers = {
        P1: [
            answer(
                P1,
                1,
                "answer 1",
                (UNKNOWN, ""),
                ("https://dealer.example.com/printers", "Printers"),
            ),
            answer(P1, 2, "answer 2", (UNKNOWN, "Thoughts on widgets"), (WIDGET, "Widget | Acme")),
        ],
        P2: [answer(P2, 3, "answer 3", (UNKNOWN + "?utm_source=chatgpt.com", "Thoughts"))],
    }
    connection = market(tmp_path / "list.sqlite", answers)
    try:
        todo = unfiled_pages(connection, CLIENT, period="all")
        assert todo == [
            (UNKNOWN_KEY, "Thoughts on widgets", 3),  # the longest title any answer showed
            ("dealer.example.com/printers", "Printers", 1),
        ]
        # Exactly the pages the overview shows as not classified, counted the same way.
        everything = row(build_overview(connection, CLIENT, period="all"), "All citations")
        unfiled = next(t for t in everything.types if t.page_type == UNCLASSIFIED)
        assert (unfiled.pages, unfiled.citations) == (len(todo), sum(p.citations for p in todo))
    finally:
        connection.close()


def test_the_work_list_follows_the_scope_it_is_asked_for(conn: sqlite3.Connection) -> None:
    assert [p.key for p in unfiled_pages(conn, CLIENT)] == [UNKNOWN_KEY]
    assert unfiled_pages(conn, CLIENT, engines=["PERPLEXITY"]) == []
    assert unfiled_pages(conn, CLIENT.model_copy(update={"lob": "Another line"})) == []
    with pytest.raises(ValueError, match="period"):
        unfiled_pages(conn, CLIENT, period="last tuesday")


def test_a_page_already_read_stays_on_the_work_list(conn: sqlite3.Connection) -> None:
    # The list is what the rules cannot file. Which of those still need asking is the
    # reader's question, so a pass can report "wanted" and "already read" from one list.
    read = Enrichment(page_types={UNKNOWN_KEY: "blog_article"})
    assert (
        kinds(row(build_overview(conn, CLIENT, enrichment=read), "All citations")).get(UNCLASSIFIED)
        is None
    )
    assert [p.key for p in unfiled_pages(conn, CLIENT)] == [UNKNOWN_KEY]


def test_the_loader_hands_stored_readings_to_the_overview(tmp_path: Path) -> None:
    connection = market(tmp_path / "read.sqlite", ANSWERS)
    try:
        research = ResearchStore(tmp_path / "read.sqlite")
        vendor = EnrichmentStore(tmp_path / "read.sqlite")

        def reading(key: str, status: ReadingStatus, kind: str) -> PageReading:
            return PageReading(
                page_key=key,
                page_type=kind,
                status=status,
                confidence=0.9,
                title="Thoughts",
                model="judge",
                rubric_version="r1",
                cost_usd=0.0002,
                read_at=AT,
            )

        vendor.save_readings(
            [
                reading(UNKNOWN_KEY, ReadingStatus.OK, "blog_article"),
                reading("never-cited.example/x", ReadingStatus.OK, "news"),
                reading("unknowable.example/x", ReadingStatus.UNDETERMINED, ""),
            ]
        )

        def load(**extra: object) -> Enrichment:
            return load_enrichment(connection, research, project_id="p1", lob=LOB, **extra)

        # With or without a Semrush market: a page's kind is not a market figure.
        for enrichment in (load(vendor=vendor), load(vendor=vendor, database="us")):
            assert enrichment.page_types == {
                UNKNOWN_KEY: "blog_article",
                "never-cited.example/x": "news",
            }
            coverage = build_overview(connection, CLIENT, enrichment=enrichment).enrichment
            assert (coverage.pages_by_reader, coverage.pages_unclassified) == (1, 0)
        assert load().page_types == {}
    finally:
        connection.close()
