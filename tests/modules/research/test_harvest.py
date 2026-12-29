"""New prompts are read off stored result pages, counted, and never dropped (ADR 0035)."""

from __future__ import annotations

import io
from datetime import timedelta

import pytest
from openpyxl import load_workbook

from src.integrations.schemas import Engine
from src.modules.prompt_tracking.schemas import (
    DecisionStage,
    MasterPromptRecord,
    OrganicRankSnapshot,
    PromptType,
    RankQueryKind,
    SearchIntent,
    Verdict,
)
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB
from src.modules.research.harvest import (
    Harvest,
    Novelty,
    QuerySource,
    from_pages,
    known_brands,
    prompt_candidates,
    prompt_key,
    variant_key,
)
from src.modules.research.matrix import Entity, PromptInfo, entities_for, topic_rows
from src.modules.research.matrix import answer_facts as facts_for
from src.modules.research.schemas import (
    BrandCandidate,
    BrandDecision,
    BrandKind,
    DecisionStatus,
    PromptDecision,
    PromptDecisionStatus,
)
from src.modules.research.service import build_view
from src.modules.research.store import ResearchStore
from src.modules.research.workbook import build_research_workbook
from tests.modules.research.conftest import NOW, PROMPT_A, PROMPT_B, make_sample

PROMPT_C = "cccccccc00000003"
TRACKED = {
    PROMPT_A: PromptInfo("copier leasing nyc", "Leasing", "copier leasing nyc"),
    PROMPT_B: PromptInfo("copier lease near me", "Near me", "copier lease near me"),
    PROMPT_C: PromptInfo("best copier leasing companies", "Leasing", "copier leasing companies"),
}


def page(  # noqa: PLR0913 - a builder; every argument is one field of the stored page
    prompt_id: str,
    *,
    questions: tuple[str, ...] = (),
    searches: tuple[str, ...] = (),
    run_id: str = "run1",
    minute: int = 0,
    kind: RankQueryKind = RankQueryKind.PROMPT,
) -> tuple[str, str, OrganicRankSnapshot]:
    return (
        prompt_id,
        run_id,
        OrganicRankSnapshot(
            query="q",
            query_kind=kind,
            captured_at=NOW + timedelta(minutes=minute),
            samples=1,
            paa_questions=list(questions),
            related_searches=list(searches),
        ),
    )


def _record(prompt_id: str) -> MasterPromptRecord:
    return MasterPromptRecord(
        prompt_id=prompt_id,
        lob="Copier Leasing NYC",
        subtopic="Leasing",
        core_keyword="copier leasing",
        search_volume=0,
        prompt_text=f"prompt {prompt_id}",
        search_intent=SearchIntent.COMMERCIAL,
        decision_stage=DecisionStage.CONSIDERATION,
        prompt_type=PromptType.NON_BRANDED,
        web_triggers=True,
        verdict=Verdict.KEEP,
        verdict_reason="test",
    )


def by_text(rows: list) -> dict:
    return {c.text: c for c in rows}


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("How does a copier lease work?", "how do copier leases work"),
        ("Is it better to lease or buy a copier?", "Is it better to buy or lease copiers?"),
        ("Copier leasing near me", "copier lease near me"),
        ("What\u2019s the price of copies?", "whats the pricing of a copy"),
        ("Leasing companies for businesses", "leasing company for business"),
    ],
)
def test_two_wordings_of_one_question_share_a_key(one: str, other: str) -> None:
    assert variant_key(one) == variant_key(other)


def test_keys_keep_what_changes_the_question() -> None:
    # A synonym, a question word and a modal each make it a different question.
    assert variant_key("copier lease cost") != variant_key("photocopier lease cost")
    assert variant_key("how to lease a copier") != variant_key("why lease a copier")
    assert variant_key("can you lease a copier") != variant_key("should you lease a copier")
    # Short words and words that only look inflected are left alone.
    assert variant_key("gas bus string") == "bus gas string"
    assert prompt_key("  Flynn\u2019s:  Copier-Leasing, NYC! ") == "flynns copier leasing nyc"
    # A text made only of filler keeps its wording instead of an empty key.
    assert variant_key("Is it you?") == "is it you"


def test_pages_are_read_for_both_lists_and_counted_even_when_empty() -> None:
    harvest = from_pages(
        [
            page(PROMPT_A, questions=("How much   does a copier lease cost?", "", "??")),
            page(PROMPT_A, searches=("copier lease cost", "x" * 301), minute=1),
            page(PROMPT_B, minute=2),
        ]
    )
    assert (harvest.pages, harvest.prompts) == (3, 2)
    assert [(h.text, h.source) for h in harvest.queries] == [
        ("How much does a copier lease cost?", QuerySource.QUESTION),
        ("copier lease cost", QuerySource.SEARCH),
    ]
    assert from_pages([]) == Harvest()


def test_one_row_per_wording_ordered_by_how_many_prompts_pages_showed_it() -> None:
    harvest = from_pages(
        [
            page(PROMPT_A, questions=("How does a copier lease work?",), searches=("Xerox",)),
            page(PROMPT_A, questions=("How does a copier lease work?",), run_id="run2", minute=5),
            page(PROMPT_B, questions=("How do copier leases work?",), minute=1),
            page(PROMPT_C, questions=("How does a copier lease work?", "Why lease?"), minute=2),
            page(PROMPT_C, searches=("why lease",), minute=3, kind=RankQueryKind.KEYWORD),
        ]
    )
    rows = prompt_candidates(harvest, TRACKED)

    assert [c.text for c in rows] == ["How does a copier lease work?", "Why lease?", "Xerox"]
    top = rows[0]
    assert (top.seen_on, top.tracked, top.pages, top.runs) == (3, 3, 4, 2)
    assert top.spellings == ("How do copier leases work?",)
    assert top.key == "copier how leas work"
    assert top.question is True
    assert top.topic == "Leasing"  # two of the three prompts that showed it are filed there
    # The prompt whose pages showed it most comes first.
    assert top.surfaced_by[0] == "copier leasing nyc"
    assert (top.first_seen, top.last_seen) == (NOW, NOW + timedelta(minutes=5))
    assert (top.novelty, top.status) == (Novelty.NEW, "pending")

    # A question and a related search with one wording are one row, shown as the question.
    why = rows[1]
    assert why.sources == ("people_also_ask", "related_search")
    # Case and punctuation are not a second wording, so nothing is listed beside it.
    assert (why.text, why.seen_on, why.pages, why.spellings) == ("Why lease?", 1, 2, ())
    assert rows[2].question is False


def test_new_is_measured_against_the_tracked_set() -> None:
    harvest = from_pages(
        [
            page(
                PROMPT_A,
                searches=(
                    "Copier Leasing NYC",
                    "copier leases near me",
                    "nyc copier leasing",
                    "copier rental nyc",
                ),
            )
        ]
    )
    rows = by_text(prompt_candidates(harvest, TRACKED))

    # The first and third search are one wording, and one of its spellings is a tracked prompt.
    assert rows["Copier Leasing NYC"].novelty is Novelty.TRACKED
    assert rows["Copier Leasing NYC"].variant_of == "copier leasing nyc"
    assert rows["copier leases near me"].novelty is Novelty.VARIANT
    assert rows["copier leases near me"].variant_of == "copier lease near me"
    assert rows["copier rental nyc"].novelty is Novelty.NEW
    # New rows lead, then variants, then what is already tracked.
    assert [c.novelty for c in prompt_candidates(harvest, TRACKED)] == [
        Novelty.NEW,
        Novelty.VARIANT,
        Novelty.TRACKED,
    ]


def _brand(name: str, *spellings: str, status: str = "pending") -> BrandCandidate:
    return BrandCandidate(
        brand_key=name.casefold(),
        name=name,
        kind=BrandKind.COMPANY,
        spellings=list(spellings or (name,)),
        answers=1,
        prompts=1,
        occurrences=1,
        mean_order=1.0,
        share=0.5,
        share_low=0.1,
        share_high=0.9,
        status=status,
    )


def test_a_row_naming_a_brand_or_a_forum_says_so_and_stays(client) -> None:
    decisions = [
        BrandDecision(
            project_id="p1",
            brand_key="world trade copiers",
            status=DecisionStatus.RIVAL,
            name="World Trade Copiers",
            terms=["World Trade Copiers"],
        ),
        BrandDecision(
            project_id="p1", brand_key="xerox", status=DecisionStatus.IGNORED, name="Xerox"
        ),
    ]
    discovered = [
        _brand("Pahoda Copiers", "Pahoda Copiers", "Pahoda"),
        _brand("Copier Lease"),  # a phrase of the market the reader took for a name
        _brand("Xerox", status="ignored"),
    ]
    brands = known_brands(
        entities_for(client, decisions),
        decisions,
        discovered,
        tracked=[p.prompt_text for p in TRACKED.values()],
    )
    assert [(b.label, b.origin) for b in brands if b.origin in ("ignored", "not ruled on")] == [
        ("Xerox", "ignored"),
        ("Pahoda Copiers", "not ruled on"),
    ]

    harvest = from_pages(
        [
            page(
                PROMPT_A,
                questions=("Is Flynn\u2019s any good?",),
                searches=(
                    "world trade copiers reviews",
                    "Xerox lease services",
                    "pahoda copiers & printers",
                    "copier lease cost",
                    "copier lease reddit",
                    "copier technician jobs",
                    "xerox stock",
                    "copier repair course",
                ),
            )
        ]
    )
    rows = by_text(prompt_candidates(harvest, TRACKED, brands=brands))

    assert len(rows) == 9  # noqa: PLR2004 - every text read is a row
    assert rows["Is Flynn\u2019s any good?"].names_client is True
    assert rows["Is Flynn\u2019s any good?"].names == ("Flynn's",)
    assert rows["world trade copiers reviews"].names == ("World Trade Copiers",)
    assert rows["Xerox lease services"].names == ("Xerox (ignored)",)
    assert rows["pahoda copiers & printers"].names == ("Pahoda Copiers (not ruled on)",)
    assert rows["copier lease cost"].names == ()  # "Copier Lease" is not a name here
    assert rows["copier lease cost"].flag == ""
    assert rows["copier lease reddit"].flag == "looks up a site or a contact"
    assert rows["copier technician jobs"].flag == "jobs or careers"
    assert rows["xerox stock"].flag == "investor query"
    assert rows["copier repair course"].flag == "study or training"
    assert rows["copier lease cost"].intent == "TRANSACTIONAL"
    assert rows["copier lease cost"].stage == "DECISION"


def test_a_blank_term_never_makes_every_candidate_name_the_brand() -> None:
    brands = [
        Entity("xerox", "Xerox", ("", " ", "Xerox"), "accepted"),
        Entity("x", "X", ("",), "accepted"),
    ]
    harvest = from_pages([page(PROMPT_A, searches=("copier lease cost", "xerox lease"))])
    rows = by_text(prompt_candidates(harvest, TRACKED, brands=brands))
    assert rows["copier lease cost"].names == ()
    assert rows["xerox lease"].names == ("Xerox",)


def test_with_no_tracked_vocabulary_every_pending_spelling_counts() -> None:
    brands = known_brands([], [], [_brand("Copier Lease"), _brand("Copier Lease")])
    assert [(b.label, b.terms) for b in brands] == [("Copier Lease", ("Copier Lease",))]


def test_a_ruling_follows_the_wording_and_volume_fills_only_when_on_file() -> None:
    harvest = from_pages(
        [
            page(
                PROMPT_A,
                questions=("How do copier leases work?", "Why lease a copier?"),
                searches=("copier rental nyc", "lease a copier in nyc"),
            )
        ]
    )
    rulings = [
        PromptDecision(
            project_id="p1",
            prompt_key=variant_key("How does a copier lease work?"),  # ruled under another wording
            status=PromptDecisionStatus.TRACK,
            text="How does a copier lease work?",
            note="core question",
            decided_by="analyst",
        ),
        PromptDecision(
            project_id="p1",
            prompt_key=variant_key("copier rental nyc"),
            status=PromptDecisionStatus.DISMISSED,
            text="copier rental nyc",
        ),
    ]
    rows = by_text(
        prompt_candidates(
            harvest,
            TRACKED,
            decisions=rulings,
            volumes={
                prompt_key("How do copier leases work?"): 1000,
                prompt_key("lease a copier in nyc"): 200,
                prompt_key("Why lease a copier?"): 0,
            },
            engines=[Engine.CHATGPT_SEARCH.value, Engine.GOOGLE_AI_OVERVIEW.value],
        )
    )

    tracked = rows["How do copier leases work?"]
    assert (tracked.status, tracked.note, tracked.decided_by) == (
        "track",
        "core question",
        "analyst",
    )
    assert rows["copier rental nyc"].status == "dismissed"
    # A question takes the prompt ratios: 1000 x (0.115 + 0.20).
    assert (tracked.search_volume, tracked.ai_volume) == (1000, 315)
    # A related search is a search query: 200 x (0.115 + 1.00).
    search = rows["lease a copier in nyc"]
    assert (search.search_volume, search.ai_volume) == (200, 223)
    # Nothing on file, or a zero, is an unknown and not a zero.
    assert (rows["copier rental nyc"].search_volume, rows["copier rental nyc"].ai_volume) == (
        None,
        None,
    )
    assert rows["Why lease a copier?"].search_volume is None


def test_prompt_rulings_are_per_project_replaceable_and_withdrawable(settings) -> None:
    store = ResearchStore(settings.tracker_db_path)
    ruling = PromptDecision(
        project_id="p1",
        prompt_key="copier how leas work",
        status=PromptDecisionStatus.TRACK,
        text="How does a copier lease work?",
        note="core question",
        decided_by="analyst",
    )
    store.decide_prompt(ruling)
    store.decide_prompt(ruling.model_copy(update={"project_id": "p2"}))
    assert store.prompt_decisions("p1") == [ruling]

    store.decide_prompt(ruling.model_copy(update={"status": PromptDecisionStatus.DISMISSED}))
    assert [d.status for d in store.prompt_decisions("p1")] == [PromptDecisionStatus.DISMISSED]
    assert store.withdraw_prompt("p1", "copier how leas work") is True
    assert store.withdraw_prompt("p1", "copier how leas work") is False
    assert store.prompt_decisions("p1") == []
    assert [d.status for d in store.prompt_decisions("p2")] == [PromptDecisionStatus.TRACK]


def test_stored_pages_come_back_for_every_run_and_kind_oldest_first(tmp_path) -> None:
    db = TimeSeriesDB(tmp_path / "t.sqlite")
    assert db.organic_pages([]) == []
    for prompt_id in (PROMPT_A, PROMPT_B, PROMPT_C):
        db.upsert_prompt(_record(prompt_id), "Flynn's")
    for prompt_id, run_id, stored in (
        page(PROMPT_A, questions=("later",), run_id="run2", minute=9),
        page(PROMPT_A, questions=("first",), searches=("s",), kind=RankQueryKind.KEYWORD),
        page(PROMPT_B, questions=("other",), minute=1),
        page(PROMPT_C, questions=("not asked for",), minute=2),
    ):
        db.record_organic(prompt_id, stored, run_id)

    pages = db.organic_pages([PROMPT_B, PROMPT_A, PROMPT_A])
    assert [(pid, run, p.paa_questions) for pid, run, p in pages] == [
        (PROMPT_A, "run1", ["first"]),
        (PROMPT_B, "run1", ["other"]),
        (PROMPT_A, "run2", ["later"]),
    ]
    assert pages[0][2].related_searches == ["s"]
    assert pages[0][2].query_kind is RankQueryKind.KEYWORD
    assert from_pages(pages).pages == 3  # noqa: PLR2004


def test_the_workbook_lists_new_prompts_with_the_count_that_put_them_there(client) -> None:
    harvest = from_pages(
        [
            page(PROMPT_A, questions=("How does a copier lease work?", "=cmd|'/c calc'!A1")),
            page(
                PROMPT_B,
                questions=("How do copier leases work?", "How does a copier lease work?"),
                minute=1,
            ),
            page(PROMPT_B, searches=("Copier Lease Near Me", "copier lease reddit"), minute=2),
        ]
    )
    prompts = {
        PROMPT_A: PromptInfo("copier leasing nyc", "Leasing", "copier leasing nyc", 1000),
        PROMPT_B: PromptInfo("copier lease near me", "Near me", "copier lease near me"),
    }
    view = build_view(
        "Flynn's NYC",
        client,
        [make_sample("Flynn's leases copiers."), make_sample("Nobody.", prompt_id=PROMPT_B)],
        prompts,
        [],
        [],
        answers_read=0,
        now=NOW,
        harvest=harvest,
        prompt_decisions=[
            PromptDecision(
                project_id="p1",
                prompt_key=variant_key("How does a copier lease work?"),
                status=PromptDecisionStatus.TRACK,
                text="How does a copier lease work?",
            )
        ],
        candidate_volumes={prompt_key("How does a copier lease work?"): 2000},
    )
    assert (view.pages, view.page_prompts, view.volumes_known) == (3, 2, 1)
    assert view.tracked_prompts >= len(view.prompts)

    book = load_workbook(io.BytesIO(build_research_workbook(view)))
    assert book.sheetnames.index("New prompts") == book.sheetnames.index("Sources") - 1
    sheet = book["New prompts"]
    header = [c.value for c in sheet[1]]
    rows = [dict(zip(header, r, strict=True)) for r in sheet.iter_rows(min_row=2, values_only=True)]

    top = rows[0]
    assert top["Prompt"] == "How does a copier lease work?"
    assert (top["Ruling"], top["New or tracked"], top["Type"]) == ("track", "new", "Question")
    assert top["Seen on (tracked prompts' pages)"] == 2  # noqa: PLR2004
    assert top["Share of tracked prompts"] == "100%"
    assert top["Other wordings"] == "How do copier leases work?"
    assert top["Shown beside (tracked prompts)"] == "copier lease near me | copier leasing nyc"
    assert top["Search volume"] == 2000  # noqa: PLR2004
    assert top["AI-adjusted search volume"] == 230  # noqa: PLR2004 - one platform, 2000 x 0.115
    assert top["First seen"] == "2026-12-28"
    assert sheet.cell(row=2, column=3).fill.fgColor.rgb.endswith("DDF0DD")

    shown = {r["Prompt"]: r for r in rows}
    assert "'=cmd|'/c calc'!A1" in shown  # a page's text is shown, never run
    assert shown["copier lease reddit"]["Check before tracking"] == "looks up a site or a contact"
    assert shown["Copier Lease Near Me"]["New or tracked"] == "tracked"
    assert shown["Copier Lease Near Me"]["Variant of (tracked prompt)"] == "copier lease near me"
    assert shown["Copier Lease Near Me"]["Search volume"] is None

    summary = {r[0]: r[1] for r in book["Summary"].iter_rows(values_only=True) if r[0]}
    assert summary["  result pages read"] == "3 page(s) for 2 tracked prompt(s)"
    assert summary["  new prompts"] == 3  # noqa: PLR2004
    assert summary["  of which questions"] == 2  # noqa: PLR2004
    assert summary["  of which name no brand and carry no check"] == 2  # noqa: PLR2004
    assert summary["  already tracked"] == 1
    assert summary["  marked to track"] == 1
    assert summary["Tracked prompts with a search volume on file"] == "1 of 2"
    method = " ".join(str(r[1]) for r in book["Method"].iter_rows(values_only=True))
    assert "no engine was asked anything to build it" in method
    assert "not a measure of demand" in method


def test_a_project_with_no_stored_pages_still_gets_its_workbook(client) -> None:
    view = build_view("Flynn's NYC", client, [], {}, [], [], answers_read=0, now=NOW)
    book = load_workbook(io.BytesIO(build_research_workbook(view)))
    assert book["New prompts"].max_row == 1
    summary = {r[0]: r[1] for r in book["Summary"].iter_rows(values_only=True) if r[0]}
    assert summary["  result pages read"] == "none stored"


def test_a_candidate_shown_beside_many_prompts_names_five_and_counts_the_rest(client) -> None:
    ids = [f"{i:08d}00000000" for i in range(7)]
    prompts = {pid: PromptInfo(f"copier prompt {i}", "Leasing") for i, pid in enumerate(ids)}
    harvest = from_pages(
        [page(pid, questions=("Why lease?",), minute=i) for i, pid in enumerate(ids)]
    )
    view = build_view(
        "Flynn's NYC", client, [], prompts, [], [], answers_read=0, now=NOW, harvest=harvest
    )
    sheet = load_workbook(io.BytesIO(build_research_workbook(view)))["New prompts"]
    header = [c.value for c in sheet[1]]
    beside = sheet.cell(row=2, column=header.index("Shown beside (tracked prompts)") + 1).value
    assert beside.count(" | ") == 5  # noqa: PLR2004
    assert beside.endswith("and 2 more")


def test_a_keyword_two_prompts_share_is_counted_once_in_the_topic(client) -> None:
    shared = "copier leasing"
    prompts = {
        PROMPT_A: PromptInfo("who leases copiers in nyc", "Leasing", shared, 1000, shared),
        PROMPT_B: PromptInfo("which copier lease is best", "Leasing", shared, 1000, shared),
        PROMPT_C: PromptInfo("copier lease near me", "Leasing", "copier lease near me", 300),
    }
    samples = [
        make_sample("Flynn's leases copiers.", prompt_id=pid, minute=i)
        for i, pid in enumerate(prompts)
    ]
    entities = entities_for(client, [])
    (topic,) = topic_rows(facts_for(samples, entities), entities, prompts)
    assert topic.prompts == 3  # noqa: PLR2004
    assert topic.search_volume == 1300  # noqa: PLR2004 - 1000 once, plus 300
    # ChatGPT's ratio on 1000, once (115), and on the other keyword's 300 (34).
    assert topic.ai_volume == 149  # noqa: PLR2004
