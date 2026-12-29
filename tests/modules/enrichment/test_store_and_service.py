"""The enrichment store and its two capped passes. No test here touches the network."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src.core.errors import ConfigurationError, IntegrationError, UpstreamClientError
from src.integrations.schemas import DomainRecord, KeywordRecord, KeywordSource
from src.modules.enrichment.schemas import (
    DomainTraffic,
    KeywordVolume,
    LookupOutcome,
    PromptKeyword,
    PromptRef,
)
from src.modules.enrichment.service import (
    UNITS_PER_LOOKUP,
    enrich_traffic,
    enrich_volumes,
    semrush_database,
    traffic_lookups,
    volume_lookups,
)
from src.modules.enrichment.store import EnrichmentStore

NOW = datetime(2026, 12, 28, 9, tzinfo=UTC)
SEED = "mass spectrometry"
Q1 = PromptRef("p1", "Which triple quad should I buy?", core_keyword=SEED)
Q2 = PromptRef("p2", "Is a QTOF better than an Orbitrap?", core_keyword=SEED)
KW = PromptRef("p3", "Copier Leasing NYC", core_keyword="copier leasing nyc")
PIPELINE = PromptRef(
    "p4", "What is spend analysis?", core_keyword="spend analysis", stored_volume=900
)
OWN1 = "which triple quad should i buy"
OWN2 = "is a qtof better than an orbitrap"


class Vendor:
    """A scripted Semrush: a volume, `None` for no data, or an exception to raise."""

    def __init__(
        self,
        volumes: dict[str, int | None | Exception] | None = None,
        traffic: dict[str, int | None | Exception] | None = None,
    ) -> None:
        self._volumes = volumes or {}
        self._traffic = traffic or {}
        self.asked: list[tuple[str, str | None]] = []
        self._units = 500  # units already billed before the pass; a pass counts its own

    @property
    def units_consumed(self) -> int:
        return self._units

    def phrase_all(self, phrase: str, *, database: str | None = None) -> KeywordRecord | None:
        self.asked.append((phrase, database))
        answer = self._volumes.get(phrase)
        if isinstance(answer, Exception):
            raise answer
        if answer is None:
            return None
        self._units += UNITS_PER_LOOKUP
        return KeywordRecord(
            keyword=phrase,
            search_volume=answer,
            cpc=1.5,
            competition=0.4,
            database=database or "us",
            source=KeywordSource.PHRASE_ALL,
        )

    def domain_rank(self, domain: str, *, database: str | None = None) -> DomainRecord | None:
        self.asked.append((domain, database))
        answer = self._traffic.get(domain)
        if isinstance(answer, Exception):
            raise answer
        if answer is None:
            return None
        self._units += UNITS_PER_LOOKUP
        return DomainRecord(
            domain=domain,
            rank=7,
            organic_keywords=answer // 10,
            organic_traffic=answer,
            database=database or "us",
        )


@pytest.fixture
def store(tmp_path: Path) -> EnrichmentStore:
    return EnrichmentStore(tmp_path / "tracker.sqlite")


def volumes_pass(store: EnrichmentStore, vendor: Vendor, prompts: list[PromptRef], **kw: object):
    options: dict[str, object] = {"database": "us", "max_units": 1000, "ttl_days": 30, "now": NOW}
    options.update(kw)
    return enrich_volumes(store, vendor, prompts, **options)  # type: ignore[arg-type]


def traffic_pass(store: EnrichmentStore, vendor: Vendor, domains: list[str], **kw: object):
    options: dict[str, object] = {"database": "us", "max_units": 1000, "ttl_days": 30, "now": NOW}
    options.update(kw)
    return enrich_traffic(store, vendor, domains, **options)  # type: ignore[arg-type]


# -- the store ------------------------------------------------------------------


def test_the_store_can_be_opened_twice_over_the_same_file(tmp_path: Path) -> None:
    path = tmp_path / "tracker.sqlite"
    EnrichmentStore(path).save_volume(
        KeywordVolume(
            keyword="a", database="us", status=LookupOutcome.OK, search_volume=5, fetched_at=NOW
        )
    )
    assert EnrichmentStore(path).volumes("us", ["a"])["a"].search_volume == 5


def test_a_volume_is_kept_per_database_and_the_latest_answer_wins(store: EnrichmentStore) -> None:
    def row(database: str, volume: int | None, when: datetime) -> KeywordVolume:
        return KeywordVolume(
            keyword="life insurance",
            database=database,
            status=LookupOutcome.NO_DATA if volume is None else LookupOutcome.OK,
            search_volume=volume or 0,
            cpc=2.5,
            competition=0.9,
            fetched_at=when,
        )

    store.save_volume(row("us", 90_000, NOW))
    store.save_volume(row("ca", 22_000, NOW))
    assert store.volumes("us", ["life insurance"])["life insurance"].search_volume == 90_000
    assert store.volumes("ca", ["life insurance"])["life insurance"].search_volume == 22_000
    assert store.volumes("hk", ["life insurance"]) == {}
    assert store.volumes("us", []) == {}

    later = NOW + timedelta(days=40)
    store.save_volume(row("us", None, later))
    dropped = store.volumes("us", ["life insurance", "never asked"])
    assert set(dropped) == {"life insurance"}
    assert dropped["life insurance"].status is LookupOutcome.NO_DATA
    assert dropped["life insurance"].fetched_at == later


def test_traffic_round_trips_and_can_be_read_whole_or_by_domain(store: EnrichmentStore) -> None:
    for domain, visits in (("a.com", 100), ("b.com", 0)):
        store.save_traffic(
            DomainTraffic(
                domain=domain,
                database="us",
                status=LookupOutcome.OK if visits else LookupOutcome.NO_DATA,
                organic_traffic=visits,
                organic_keywords=visits * 2,
                rank=3,
                fetched_at=NOW,
            )
        )
    assert set(store.traffic("us")) == {"a.com", "b.com"}
    assert store.traffic("us", ["a.com", "zzz.com"])["a.com"].organic_keywords == 200
    assert store.traffic("us", []) == {}
    assert store.traffic("uk") == {}


def test_a_keyword_ruling_replaces_the_last_one_and_can_be_withdrawn(
    store: EnrichmentStore,
) -> None:
    def ruling(keyword: str) -> PromptKeyword:
        return PromptKeyword(prompt_id="p1", keyword=keyword, decided_by="analyst", decided_at=NOW)

    store.map_keyword(ruling("triple quad"))
    store.map_keyword(ruling("triple quadrupole mass spectrometer"))
    assert store.keyword_map(["p1", "p2"])["p1"].keyword == "triple quadrupole mass spectrometer"
    assert store.keyword_map([]) == {}
    assert store.unmap_keyword("p1") is True
    assert store.unmap_keyword("p1") is False
    assert store.keyword_map(["p1"]) == {}


# -- which database -------------------------------------------------------------


@pytest.mark.parametrize(
    ("country", "database"),
    [("US", "us"), ("ca", "ca"), ("GB", "uk"), (" hk ", "hk"), (None, "us"), ("", "us")],
)
def test_a_project_is_read_against_its_own_market(country: str | None, database: str) -> None:
    assert semrush_database(country, "US") == database


# -- search volume ----------------------------------------------------------------


def test_a_question_is_asked_as_itself_then_as_its_keyword_which_is_asked_once(
    store: EnrichmentStore,
) -> None:
    vendor = Vendor({SEED: 40_000})
    summary = volumes_pass(store, vendor, [Q1, Q2])

    # Own text, the shared keyword once, then the second prompt's own text only.
    assert [phrase for phrase, _ in vendor.asked] == [OWN1, SEED, OWN2]
    assert {database for _, database in vendor.asked} == {"us"}
    assert (summary.wanted, summary.looked_up, summary.found, summary.no_data) == (3, 3, 1, 2)
    # Semrush bills the row it returned, not the two it did not.
    assert summary.units == UNITS_PER_LOOKUP
    assert (summary.stopped, summary.remaining, summary.errors) == ("", 0, 0)
    stored = store.volumes("us", [OWN1, OWN2, SEED])
    assert stored[SEED].search_volume == 40_000
    assert stored[SEED].cpc == pytest.approx(1.5)
    assert stored[OWN1].status is LookupOutcome.NO_DATA


def test_a_keyword_prompt_is_asked_once_and_a_pipeline_prompt_never(store: EnrichmentStore) -> None:
    vendor = Vendor({"copier leasing nyc": 720})
    summary = volumes_pass(store, vendor, [KW, PIPELINE])
    assert [phrase for phrase, _ in vendor.asked] == ["copier leasing nyc"]
    assert (summary.wanted, summary.found) == (1, 1)


def test_a_second_pass_asks_nothing_until_the_figures_are_out_of_date(
    store: EnrichmentStore,
) -> None:
    volumes_pass(store, Vendor({SEED: 40_000}), [Q1, Q2])

    again = Vendor({SEED: 40_000})
    summary = volumes_pass(store, again, [Q1, Q2], now=NOW + timedelta(days=29))
    assert again.asked == []
    assert (summary.wanted, summary.looked_up, summary.units) == (0, 0, 0)
    assert summary.reused == 3

    stale = Vendor({SEED: 41_000})
    summary = volumes_pass(store, stale, [Q1, Q2], now=NOW + timedelta(days=30))
    assert len(stale.asked) == 3
    assert store.volumes("us", [SEED])[SEED].search_volume == 41_000


def test_the_pass_stops_before_the_lookup_that_could_pass_the_cap(store: EnrichmentStore) -> None:
    prompts = [PromptRef(f"k{i}", f"keyword {i}") for i in range(5)]
    vendor = Vendor({f"keyword {i}": 100 + i for i in range(5)})
    summary = volumes_pass(store, vendor, prompts, max_units=25)

    assert len(vendor.asked) == 2
    assert (summary.units, summary.stopped, summary.remaining) == (20, "budget", 3)
    assert summary.units <= summary.max_units

    # The next pass picks up exactly where the cap cut it.
    summary = volumes_pass(store, vendor, prompts, max_units=1000)
    assert [phrase for phrase, _ in vendor.asked[2:]] == ["keyword 2", "keyword 3", "keyword 4"]
    assert (summary.stopped, summary.remaining) == ("", 0)


def test_a_cap_below_one_lookup_asks_nothing(store: EnrichmentStore) -> None:
    vendor = Vendor({"copier leasing nyc": 720})
    for cap in (0, UNITS_PER_LOOKUP - 1, -5):
        summary = volumes_pass(store, vendor, [KW], max_units=cap)
        assert (summary.looked_up, summary.stopped, summary.remaining) == (0, "budget", 1)
    assert vendor.asked == []


def test_a_failed_lookup_is_not_stored_and_the_seed_does_not_stand_in_for_it(
    store: EnrichmentStore,
) -> None:
    vendor = Vendor({OWN1: IntegrationError("semrush", "HTTP 503: down"), SEED: 40_000})
    summary = volumes_pass(store, vendor, [Q1])

    assert [phrase for phrase, _ in vendor.asked] == [OWN1]
    assert (summary.errors, summary.looked_up, summary.stopped) == (1, 0, "")
    assert "HTTP 503" in summary.last_error
    assert store.volumes("us", [OWN1, SEED]) == {}
    # Both the text and, worst case, its keyword are still to ask.
    assert summary.remaining == 2


def test_three_failures_in_a_row_end_the_pass(store: EnrichmentStore) -> None:
    prompts = [PromptRef(f"k{i}", f"keyword {i}") for i in range(6)]
    wrong_key = UpstreamClientError("semrush", 200, "ERROR 120 :: WRONG KEY - ID PAIR")
    vendor = Vendor({f"keyword {i}": wrong_key for i in range(6)})
    summary = volumes_pass(store, vendor, prompts)

    assert len(vendor.asked) == 3
    assert (summary.errors, summary.stopped, summary.remaining) == (3, "errors", 6)
    assert summary.units == 0


def test_a_success_between_failures_resets_the_count(store: EnrichmentStore) -> None:
    down = IntegrationError("semrush", "HTTP 500")
    prompts = [PromptRef(f"k{i}", f"keyword {i}") for i in range(5)]
    vendor = Vendor(
        {
            "keyword 0": down,
            "keyword 1": down,
            "keyword 2": 50,
            "keyword 3": down,
            "keyword 4": down,
        }
    )
    summary = volumes_pass(store, vendor, prompts)
    assert (len(vendor.asked), summary.errors, summary.found, summary.stopped) == (5, 4, 1, "")


def test_a_phrase_that_failed_is_not_asked_again_for_the_next_prompt(
    store: EnrichmentStore,
) -> None:
    twin = PromptRef("p9", "which triple quad should I buy??", core_keyword=SEED)
    vendor = Vendor({OWN1: IntegrationError("semrush", "timeout"), SEED: 40_000})
    summary = volumes_pass(store, vendor, [Q1, twin])
    assert [phrase for phrase, _ in vendor.asked] == [OWN1]
    assert summary.errors == 1


def test_a_missing_key_is_the_owners_problem_not_a_failed_lookup(store: EnrichmentStore) -> None:
    vendor = Vendor({"copier leasing nyc": ConfigurationError("SEMRUSH_API_KEY is not set")})
    with pytest.raises(ConfigurationError):
        volumes_pass(store, vendor, [KW])


def test_an_error_is_reported_without_anything_shaped_like_a_key(store: EnrichmentStore) -> None:
    leaky = IntegrationError("semrush", "GET /?key=0123456789abcdef0123456789abcdef failed")
    summary = volumes_pass(store, Vendor({"copier leasing nyc": leaky}), [KW])
    assert "0123456789abcdef" not in summary.last_error
    assert "[redacted]" in summary.last_error


def test_an_assigned_keyword_is_the_only_thing_asked_even_over_a_pipeline_volume(
    store: EnrichmentStore,
) -> None:
    store.map_keyword(
        PromptKeyword(prompt_id="p4", keyword="spend analytics software", decided_at=NOW)
    )
    store.map_keyword(PromptKeyword(prompt_id="p1", keyword="triple quad", decided_at=NOW))
    vendor = Vendor({"spend analytics software": 1300})
    summary = volumes_pass(store, vendor, [PIPELINE, Q1])
    assert [phrase for phrase, _ in vendor.asked] == ["spend analytics software", "triple quad"]
    assert (summary.found, summary.no_data) == (1, 1)


def test_a_row_with_a_zero_volume_is_billed_and_stored_as_no_data(store: EnrichmentStore) -> None:
    vendor = Vendor({"copier leasing nyc": 0})
    summary = volumes_pass(store, vendor, [KW])
    assert (summary.found, summary.no_data, summary.units) == (0, 1, UNITS_PER_LOOKUP)
    assert store.volumes("us", ["copier leasing nyc"])["copier leasing nyc"].status is (
        LookupOutcome.NO_DATA
    )


def test_the_worst_case_counts_a_shared_keyword_once(store: EnrichmentStore) -> None:
    wanted = volume_lookups([Q1, Q2, KW, PIPELINE], {}, {}, now=NOW, ttl_days=30)
    assert wanted == [OWN1, SEED, OWN2, "copier leasing nyc"]


def test_the_database_asked_is_the_projects(store: EnrichmentStore) -> None:
    vendor = Vendor({"copier leasing nyc": 720})
    volumes_pass(store, vendor, [KW], database="ca")
    assert vendor.asked == [("copier leasing nyc", "ca")]
    assert store.volumes("us", ["copier leasing nyc"]) == {}
    assert store.volumes("ca", ["copier leasing nyc"])["copier leasing nyc"].search_volume == 720


# -- organic traffic --------------------------------------------------------------


def test_domains_are_asked_once_each_in_the_order_given(store: EnrichmentStore) -> None:
    vendor = Vendor(traffic={"a.com": 9000, "b.com": None, "c.com": 12})
    summary = traffic_pass(store, vendor, ["a.com", " B.com ", "a.com", "", "c.com"])

    assert [domain for domain, _ in vendor.asked] == ["a.com", "b.com", "c.com"]
    assert (summary.wanted, summary.found, summary.no_data) == (3, 2, 1)
    assert summary.units == 2 * UNITS_PER_LOOKUP
    stored = store.traffic("us")
    assert stored["a.com"].organic_traffic == 9000
    assert stored["a.com"].organic_keywords == 900
    assert stored["b.com"].status is LookupOutcome.NO_DATA


def test_the_traffic_cap_cuts_the_tail_and_the_next_pass_resumes(store: EnrichmentStore) -> None:
    domains = [f"site{i}.com" for i in range(6)]
    vendor = Vendor(traffic=dict.fromkeys(domains, 100))
    summary = traffic_pass(store, vendor, domains, max_units=30)
    assert [d for d, _ in vendor.asked] == domains[:3]
    assert (summary.units, summary.stopped, summary.remaining) == (30, "budget", 3)

    summary = traffic_pass(store, vendor, domains, max_units=1000)
    assert [d for d, _ in vendor.asked[3:]] == domains[3:]
    assert (summary.reused, summary.remaining, summary.stopped) == (3, 0, "")


def test_traffic_is_reused_inside_the_ttl(store: EnrichmentStore) -> None:
    traffic_pass(store, Vendor(traffic={"a.com": 9000, "b.com": None}), ["a.com", "b.com"])
    again = Vendor(traffic={"a.com": 1})
    summary = traffic_pass(store, again, ["a.com", "b.com"], now=NOW + timedelta(days=5))
    assert again.asked == []
    assert (summary.wanted, summary.reused) == (0, 2)
    assert traffic_lookups(
        ["a.com", "b.com"], store.traffic("us"), now=NOW + timedelta(days=31), ttl_days=30
    ) == ["a.com", "b.com"]


def test_a_failed_domain_is_skipped_and_three_in_a_row_end_the_pass(store: EnrichmentStore) -> None:
    down = IntegrationError("semrush", "HTTP 502")
    vendor = Vendor(
        traffic={"a.com": down, "b.com": 50, "c.com": down, "d.com": down, "e.com": down}
    )
    summary = traffic_pass(store, vendor, ["a.com", "b.com", "c.com", "d.com", "e.com", "f.com"])

    assert [d for d, _ in vendor.asked] == ["a.com", "b.com", "c.com", "d.com", "e.com"]
    assert (summary.errors, summary.found, summary.stopped) == (4, 1, "errors")
    assert set(store.traffic("us")) == {"b.com"}
    assert summary.remaining == 5


def test_a_pass_writes_only_its_own_tables(tmp_path: Path) -> None:
    path = tmp_path / "tracker.sqlite"
    store = EnrichmentStore(path)
    traffic_pass(store, Vendor(traffic={"a.com": 9}), ["a.com"])
    volumes_pass(store, Vendor({"copier leasing nyc": 720}), [KW])
    with sqlite3.connect(path) as conn:
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    assert tables == {"keyword_volumes", "domain_traffic", "prompt_keywords", "page_readings"}


def test_progress_is_reported_after_each_lookup(store: EnrichmentStore) -> None:
    seen: list[tuple[int, int]] = []
    volumes_pass(store, Vendor({SEED: 40_000}), [Q1, Q2], progress=lambda d, t: seen.append((d, t)))
    assert seen == [(1, 3), (2, 3), (3, 3)]

    seen.clear()
    traffic_pass(
        store,
        Vendor(traffic={"a.com": 9, "b.com": None}),
        ["a.com", "b.com"],
        progress=lambda d, t: seen.append((d, t)),
    )
    assert seen == [(1, 2), (2, 2)]
