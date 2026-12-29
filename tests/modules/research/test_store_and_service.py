"""Research storage and the discovery service: a second pass pays for nothing (ADR 0033)."""

from __future__ import annotations

from src.modules.research.brands import RUBRIC_VERSION, discover_brands, sample_key
from src.modules.research.schemas import BrandDecision, DecisionStatus, ScanStatus
from src.modules.research.service import run_discovery
from src.modules.research.store import ResearchStore
from tests.modules.research.conftest import (
    MODEL,
    PROMPT_A,
    PROMPT_B,
    FakeJudge,
    brands,
    make_sample,
    outage,
)

TEXT = "World Trade Copiers and Xerox lease copiers in Manhattan."
TEXTS = {PROMPT_A: "copier leasing nyc", PROMPT_B: "lease a copier"}


def test_a_second_pass_reads_only_what_is_new(client, settings) -> None:
    store = ResearchStore(settings.tracker_db_path)
    first = [make_sample(TEXT, minute=0), make_sample(TEXT, minute=1)]
    judge = FakeJudge(brands(("World Trade Copiers", "company"), ("Xerox", "company")))

    summary = run_discovery(store, judge, first, client, settings, prompt_texts=TEXTS)
    assert (summary.scanned, summary.reused, summary.calls) == (1, 1, 1)

    again = FakeJudge(brands(("Canon", "company")))
    later = [*first, make_sample(TEXT, minute=2), make_sample("Canon leases too.", minute=3)]
    summary = run_discovery(store, again, later, client, settings, prompt_texts=TEXTS)

    assert summary.already_scanned == 2  # noqa: PLR2004
    assert summary.reused == 1  # the same text a third time, copied from the stored reading
    assert len(again.calls) == 1  # only the answer nobody had read
    keys = {s.brand_key for s in store.sightings([PROMPT_A])}
    assert keys == {"world trade copiers", "xerox", "canon"}
    coverage = store.coverage([PROMPT_A])
    assert coverage["read"] == 4  # noqa: PLR2004
    assert coverage["failed"] == 0
    assert coverage["spent_usd"] > 0


def test_a_failed_reading_never_replaces_a_good_one_and_is_retried(client, settings) -> None:
    store = ResearchStore(settings.tracker_db_path)
    sample = make_sample(TEXT)

    run_discovery(store, FakeJudge(outage()), [sample], client, settings, prompt_texts=TEXTS)
    assert store.coverage([PROMPT_A]) == {"read": 0, "failed": 1, "spent_usd": 0.0}
    assert store.scanned_keys([PROMPT_A], model=MODEL, rubric_version=RUBRIC_VERSION) == set()

    run_discovery(
        store,
        FakeJudge(brands(("Xerox", "company"))),
        [sample],
        client,
        settings,
        prompt_texts=TEXTS,
    )
    assert store.scanned_keys([PROMPT_A], model=MODEL, rubric_version=RUBRIC_VERSION) == {
        sample_key(sample)
    }

    # A later outage on the same answer (say under a forced re-read) leaves the reading alone.
    failed = discover_brands(FakeJudge(outage()), [sample], client, settings, prompt_texts=TEXTS)
    assert failed.scans[0].status is ScanStatus.UNSCORED
    store.record(failed)
    assert [s.brand_key for s in store.sightings([PROMPT_A])] == ["xerox"]
    assert store.coverage([PROMPT_A])["read"] == 1


def test_a_new_reading_replaces_the_old_sightings_for_that_answer(client, settings) -> None:
    store = ResearchStore(settings.tracker_db_path)
    sample = make_sample(TEXT)
    for reply in (brands(("World Trade Copiers", "company"), ("Xerox", "company")), brands()):
        store.record(
            discover_brands(FakeJudge(reply), [sample], client, settings, prompt_texts=TEXTS)
        )
    assert store.sightings([PROMPT_A]) == []


def test_another_model_or_rubric_does_not_count_as_read(client, settings) -> None:
    store = ResearchStore(settings.tracker_db_path)
    run_discovery(store, FakeJudge(), [make_sample(TEXT)], client, settings, prompt_texts=TEXTS)
    assert store.scanned_keys([PROMPT_A], model="other", rubric_version=RUBRIC_VERSION) == set()
    assert store.scanned_keys([PROMPT_A], model=MODEL, rubric_version="older") == set()
    assert store.known_texts([PROMPT_A], model="other", rubric_version=RUBRIC_VERSION) == {}


def test_empty_prompt_lists_ask_the_database_nothing(settings) -> None:
    store = ResearchStore(settings.tracker_db_path)
    assert store.sightings([]) == []
    assert store.scanned_keys([], model=MODEL, rubric_version=RUBRIC_VERSION) == set()
    assert store.known_texts([], model=MODEL, rubric_version=RUBRIC_VERSION) == {}
    assert store.coverage([]) == {"read": 0, "failed": 0, "spent_usd": 0.0}


def test_rulings_are_per_project_replaceable_and_withdrawable(settings) -> None:
    store = ResearchStore(settings.tracker_db_path)
    rival = BrandDecision(
        project_id="p1",
        brand_key="world trade copiers",
        status=DecisionStatus.RIVAL,
        name="World Trade Copiers",
        terms=["World Trade Copiers", "WTC"],
        decided_by="analyst",
    )
    store.decide(rival)
    store.decide(
        BrandDecision(
            project_id="p1",
            brand_key="citywide business systems",
            status=DecisionStatus.ALIAS,
            name="Citywide Business Systems",
            merged_into="citywide business machines",
        )
    )
    store.decide(rival.model_copy(update={"project_id": "p2", "status": DecisionStatus.IGNORED}))

    found = {d.brand_key: d for d in store.decisions("p1")}
    assert found["world trade copiers"].terms == ["World Trade Copiers", "WTC"]
    assert found["world trade copiers"].decided_by == "analyst"
    assert found["citywide business systems"].merged_into == "citywide business machines"
    assert [d.status for d in store.decisions("p2")] == [DecisionStatus.IGNORED]

    store.decide(rival.model_copy(update={"status": DecisionStatus.IGNORED}))
    assert {d.brand_key: d.status for d in store.decisions("p1")}[
        "world trade copiers"
    ] is DecisionStatus.IGNORED
    assert store.withdraw("p1", "world trade copiers") is True
    assert store.withdraw("p1", "world trade copiers") is False
    assert [d.brand_key for d in store.decisions("p1")] == ["citywide business systems"]


def test_an_interrupted_pass_keeps_every_reading_it_paid_for(client, settings) -> None:
    store = ResearchStore(settings.tracker_db_path)
    samples = [make_sample(f"{TEXT} v{m}", minute=m) for m in range(3)]
    judge = FakeJudge(
        brands(("Xerox", "company")),
        brands(("World Trade Copiers", "company")),
        RuntimeError("the process was killed"),
    )
    try:
        run_discovery(store, judge, samples, client, settings, prompt_texts=TEXTS)
    except RuntimeError:
        pass
    else:  # pragma: no cover - the scripted judge always raises on the third call
        raise AssertionError("the third call should have raised")

    assert store.coverage([PROMPT_A])["read"] == 2  # noqa: PLR2004
    assert {s.brand_key for s in store.sightings([PROMPT_A])} == {"xerox", "world trade copiers"}

    # The next pass pays only for the answer the interruption lost.
    resumed = FakeJudge(brands(("Canon", "company")))
    summary = run_discovery(store, resumed, samples, client, settings, prompt_texts=TEXTS)
    assert (summary.already_scanned, len(resumed.calls)) == (2, 1)
