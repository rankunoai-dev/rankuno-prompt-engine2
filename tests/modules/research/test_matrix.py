"""The bucket rule, who counts as a rival, and the three tables built on them (ADR 0033)."""

from __future__ import annotations

import pytest

from src.integrations.schemas import Engine
from src.modules.research.brands import read_reply
from src.modules.research.matrix import (
    Bucket,
    PromptInfo,
    answer_facts,
    candidates,
    classify,
    entities_for,
    prompt_rows,
    reader_recall,
    source_rows,
    topic_rows,
)
from src.modules.research.schemas import BrandDecision, DecisionStatus
from src.modules.research.volume import ai_adjusted_volume, is_search_query, ratio_for
from tests.modules.research.conftest import MODEL, NOW, PROMPT_A, PROMPT_B, brands, make_sample


def _decision(key: str, status: DecisionStatus, **extra) -> BrandDecision:
    return BrandDecision(project_id="p1", brand_key=key, status=status, name=key.title(), **extra)


WTC = _decision("world trade copiers", DecisionStatus.RIVAL, terms=["World Trade Copiers"])
PROMPTS = {
    PROMPT_A: PromptInfo("copier leasing nyc", "Leasing", "copier leasing nyc", 1000),
    PROMPT_B: PromptInfo("who leases copiers in new york?", "Leasing", "copier lease", 500),
}


@pytest.mark.parametrize(
    ("client", "rival", "answers", "bucket", "settled"),
    [
        (0, 0, 6, Bucket.OPEN, False),
        (0, 1, 6, Bucket.MISSING, False),  # one stray mention opens nothing settled
        (0, 5, 6, Bucket.MISSING, True),
        (3, 0, 6, Bucket.UNIQUE, False),
        (6, 0, 6, Bucket.UNIQUE, True),
        (2, 4, 6, Bucket.WEAK, False),
        (14, 31, 50, Bucket.WEAK, True),
        (4, 2, 6, Bucket.STRONG, False),
        (40, 10, 50, Bucket.STRONG, True),
        (3, 3, 6, Bucket.SHARED, False),
        (0, 2, 2, Bucket.MISSING, False),  # two answers cannot settle anything
        (0, 0, 0, Bucket.OPEN, False),
    ],
)
def test_classify(client: int, rival: int, answers: int, bucket: Bucket, settled: bool) -> None:
    assert classify(client, rival, answers) == (bucket, settled)


def test_entities_fold_aliases_and_leave_pending_brands_out(client) -> None:
    decisions = [
        WTC,
        _decision(
            "wtc", DecisionStatus.ALIAS, terms=["WTC Copiers"], merged_into="world trade copiers"
        ),
        _decision(
            "flynns xerox", DecisionStatus.ALIAS, terms=["Flynn's Xerox"], merged_into="client"
        ),
        _decision(
            "cds",
            DecisionStatus.ALIAS,
            terms=["CDS Office"],
            merged_into="complete document solutions",
        ),
        _decision("xerox", DecisionStatus.IGNORED),
        _decision("complete document solutions", DecisionStatus.RIVAL),  # already configured
    ]
    entities = {e.key: e for e in entities_for(client, decisions)}

    assert list(entities) == ["client", "Complete Document Solutions", "world trade copiers"]
    assert "Flynn's Xerox" in entities["client"].terms
    assert set(entities["Complete Document Solutions"].terms) == {
        "Complete Document Solutions",
        "CDS Office",
    }
    assert set(entities["world trade copiers"].terms) == {"World Trade Copiers", "WTC Copiers"}
    assert entities["world trade copiers"].origin == "accepted"
    assert "xerox" not in entities


def test_answers_are_counted_by_the_exact_matcher_any_apostrophe(client) -> None:
    samples = [
        make_sample("Flynn\u2019s Office Solutions and World Trade Copiers lease.", minute=0),
        make_sample("**World Trade Copiers** only. See https://flynns.com/x", minute=1),
        make_sample("Nobody is named here.", minute=2),
        make_sample("", minute=3),  # no text is not an answer
    ]
    facts = answer_facts(samples, entities_for(client, [WTC]))
    assert [sorted(f.named) for f in facts] == [
        ["client", "world trade copiers"],
        ["world trade copiers"],  # the client's address is not the client being named
        [],
    ]


def test_prompt_and_topic_rows_pool_answers_never_percentages(client) -> None:
    samples = [
        make_sample("World Trade Copiers.", minute=0, domains=("yelp.com",)),
        make_sample("World Trade Copiers and Flynn's.", minute=1, engine=Engine.GOOGLE_AI_MODE),
        make_sample("Flynn's.", prompt_id=PROMPT_B, minute=2, engine=Engine.GOOGLE_AI_OVERVIEW),
        make_sample("Flynn's.", prompt_id=PROMPT_B, minute=3, engine=Engine.GOOGLE_AI_OVERVIEW),
        make_sample("Flynn's.", prompt_id=PROMPT_B, minute=4, engine=Engine.GOOGLE_AI_OVERVIEW),
    ]
    entities = entities_for(client, [WTC])
    facts = answer_facts(samples, entities)

    pooled = {r.key: r for r in prompt_rows(facts, entities, PROMPTS)}
    a, b = pooled[PROMPT_A], pooled[PROMPT_B]
    assert (a.answers, a.client, a.top_rival, a.top_rival_answers) == (
        2,
        1,
        "World Trade Copiers",
        2,
    )
    assert (a.bucket, a.settled, a.sources) == (Bucket.WEAK, False, 1)
    assert (b.bucket, b.client, b.rivals) == (Bucket.UNIQUE, 3, {})
    # 1,000 searches: ChatGPT 0.115 + AI Mode as a search query 0.10.
    assert a.ai_volume == 215  # noqa: PLR2004
    # 500 searches behind a conversational prompt on AI Overviews: 0.20.
    assert b.ai_volume == 100  # noqa: PLR2004

    by_engine = prompt_rows(facts, entities, PROMPTS, by_engine=True)
    assert [(r.engine, r.bucket) for r in by_engine if r.key == PROMPT_A] == [
        ("CHATGPT_SEARCH", Bucket.MISSING),
        ("GOOGLE_AI_MODE", Bucket.SHARED),
    ]

    (topic,) = topic_rows(facts, entities, PROMPTS)
    # 4 of 5 answers name the client: pooled, not the mean of 50% and 100%.
    assert (topic.label, topic.prompts, topic.answers, topic.client) == ("Leasing", 2, 5, 4)
    assert (topic.bucket, topic.search_volume) == (Bucket.STRONG, 1500)
    assert topic.client_low < 4 / 5 < topic.client_high


def test_a_prompt_the_tracker_has_no_record_of_still_gets_a_row(client) -> None:
    entities = entities_for(client, [])
    facts = answer_facts([make_sample("Flynn's.")], entities)
    (row,) = prompt_rows(facts, entities, {})
    assert (row.label, row.ai_volume, row.bucket) == (PROMPT_A, None, Bucket.UNIQUE)
    (topic,) = topic_rows(facts, entities, {})
    assert (topic.label, topic.ai_volume) == ("(no topic)", None)


def test_source_rows_say_who_is_named_where(client) -> None:
    samples = [
        make_sample(
            "World Trade Copiers.",
            minute=0,
            domains=("yelp.com", "worldtradecopiers.com"),
            urls=("https://www.yelp.com/a", "https://www.yelp.com/b", "https://other.com/x"),
        ),
        make_sample("World Trade Copiers.", minute=1, domains=("yelp.com", "www.cds-yes.com")),
        make_sample("Flynn's.", prompt_id=PROMPT_B, minute=2, domains=("flynns.com", "yelp.com")),
    ]
    entities = entities_for(client, [WTC])
    rows = {r.domain: r for r in source_rows(answer_facts(samples, entities), entities, client)}

    yelp = rows["yelp.com"]
    assert (yelp.answers, yelp.prompts, yelp.urls) == (3, 2, 2)
    assert (yelp.client, yelp.top_rival, yelp.top_rival_answers) == (1, "World Trade Copiers", 2)
    assert yelp.bucket is Bucket.WEAK
    assert list(rows)[0] == "yelp.com"  # most cited first
    assert rows["flynns.com"].owner == "client"
    assert rows["cds-yes.com"].owner == "Complete Document Solutions"
    assert rows["worldtradecopiers.com"].owner == "World Trade Copiers"  # by its name
    assert rows["worldtradecopiers.com"].bucket is Bucket.MISSING


def test_candidates_pool_sightings_and_carry_their_ruling(client) -> None:
    text_a = "World Trade Copiers, Xerox and Flynn's Office Solutions."
    text_b = "World Trade Copiers again. Xerox Corporation too."
    a, b = make_sample(text_a, minute=0), make_sample(text_b, prompt_id=PROMPT_B, minute=1)
    reply = brands(
        ("World Trade Copiers", "company"),
        ("Xerox", "company", ["Xerox", "Xerox Corporation"]),
        ("Flynn's Office Solutions", "company"),
    )
    sightings = [
        *read_reply(reply, text_a, a, client, model=MODEL, now=NOW)[0],
        *read_reply(reply, text_b, b, client, model=MODEL, now=NOW)[0],
    ]
    rows = candidates(sightings, [WTC, _decision("xerox", DecisionStatus.IGNORED)], answers_read=4)

    assert [(c.name, c.status, c.prompts, c.answers) for c in rows] == [
        ("World Trade Copiers", "rival", 2, 2),
        ("Xerox", "ignored", 2, 2),
        ("Flynn's Office Solutions", "configured", 1, 1),
    ]
    assert rows[0].share == 0.5  # noqa: PLR2004 - two of the four answers read
    assert rows[0].share_low < 0.5 < rows[0].share_high  # noqa: PLR2004
    assert rows[1].spellings == ["Xerox", "Xerox Corporation"]
    assert rows[0].mean_order == 1.0
    assert rows[2].known_as == "client"
    # Facts carry how crowded each read answer was.
    facts = answer_facts([a, b], entities_for(client, [WTC]), sightings=sightings)
    assert [f.brands for f in facts] == [3, 2]
    assert candidates(sightings, [], answers_read=0)[0].share == 0.0


def test_ai_adjusted_volume_is_a_labelled_estimate_never_a_zero() -> None:
    assert ai_adjusted_volume(1296, Engine.CHATGPT_SEARCH, search_query=False) == 149  # noqa: PLR2004
    assert ai_adjusted_volume(1000, Engine.GOOGLE_AI_OVERVIEW, search_query=True) == 1000  # noqa: PLR2004
    assert ai_adjusted_volume(1000, Engine.GOOGLE_AI_OVERVIEW, search_query=False) == 200  # noqa: PLR2004
    assert ai_adjusted_volume(1000, Engine.COPILOT, search_query=True) == 3  # noqa: PLR2004
    assert ai_adjusted_volume(0, Engine.CHATGPT_SEARCH, search_query=True) is None
    assert ratio_for(Engine.GOOGLE_AI_MODE, search_query=True) == 0.10  # noqa: PLR2004
    assert ratio_for(Engine.PERPLEXITY, search_query=True) == 0.01  # noqa: PLR2004
    assert is_search_query("Copier  Leasing NYC", "copier leasing nyc") is True
    assert is_search_query("who leases copiers?", "copier lease") is False


def test_reader_recall_is_measured_against_the_exact_matcher(client) -> None:
    text = "World Trade Copiers, Flynn's Office Solutions and Complete Document Solutions lease."
    read = make_sample(text, minute=0)
    partly = make_sample(text + " Again.", minute=1)
    unread = make_sample(text + " Unread.", minute=2)
    everything = brands(
        ("World Trade Copiers", "company"),
        ("Flynn's Office Solutions", "company"),
        ("Complete Document Solutions", "company"),
    )
    sightings = [
        *read_reply(everything, text, read, client, model=MODEL, now=NOW)[0],
        # The reader skipped two of the three names in the second answer.
        *read_reply(
            brands(("World Trade Copiers", "company")), text, partly, client, model=MODEL, now=NOW
        )[0],
    ]
    entities = entities_for(client, [WTC])

    # Six mentions in the two answers that were read; the reader found four. The unread
    # answer is no evidence either way.
    assert reader_recall([read, partly, unread], entities, sightings) == (4, 6)
    assert reader_recall([unread], entities, sightings) == (0, 0)


def test_a_ruled_brand_carries_the_exact_count_beside_the_readers(client) -> None:
    text = "World Trade Copiers and Flynn's lease. Xerox makes them."
    a, b = make_sample(text, minute=0), make_sample(text + " Too.", minute=1)
    reply = brands(("World Trade Copiers", "company"), ("Flynn's", "company"), ("Xerox", "company"))
    # The reader saw the rival in the first answer only.
    sightings = read_reply(reply, text, a, client, model=MODEL, now=NOW)[0]
    entities = entities_for(client, [WTC])
    facts = answer_facts([a, b], entities)
    exact = {e.key: sum(1 for f in facts if e.key in f.named) for e in entities}

    rows = {c.name: c for c in candidates(sightings, [WTC], answers_read=1, exact=exact)}
    assert (rows["World Trade Copiers"].answers, rows["World Trade Copiers"].answers_exact) == (
        1,
        2,
    )
    assert rows["Flynn's"].answers_exact == 2  # noqa: PLR2004 - configured: the client's count
    assert rows["Xerox"].answers_exact is None  # pending: nothing vouches for its spellings
