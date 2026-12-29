"""Sentiment columns on the data workbook (ADR 0032).

The judge (ADR 0021) has stored per-sentence polarity since September; until
this cycle none of it reached the sheet an analyst works in. What is worth
pinning here is the arithmetic and the honesty, as everywhere else in this
module: sentences pool rather than average, a tie is reported as a tie rather
than resolved by preference, and a term that matched text about something else
is counted apart from the sentiment it would otherwise distort.
"""

from __future__ import annotations

import io
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from openpyxl import load_workbook

from src.integrations.schemas import Engine
from src.modules.prompt_tracking.schemas import MentionJudgement
from src.modules.prompt_tracking.sentiment import sentence_key
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB
from src.modules.reporting.workbook import (
    WorkbookOptions,
    build_workbook,
    resolve_runs,
)
from tests.modules.reporting.test_workbook import (
    EVEN,
    EVEN_ID,
    LOB,
    LOPSIDED,
    LOPSIDED_ID,
    RUN_A,
    RUN_B,
    RUN_C,
    START,
    seed_time_series,
)

MODEL = "claude-haiku-4-5"
RUBRIC = "2026-09-23.1"

OPTIONS = WorkbookOptions(
    market="Canada",
    brand_terms=("Manulife",),
    client_domains=("manulife.ca",),
    competitor_names=("Sun Life", "Canada Life"),
    competitor_domains=("sunlife.ca", "canadalife.ca"),
    include_summary=False,
    include_gap_analysis=False,
)

#: (prompt, run, offset-days, entity, term, sentence, polarity, attributes).
#:
#: The client reads 2 positive against 1 negative, so the verdict is positive
#: while the rate still shows the dissent. "Sun Life" carries one real mention
#: and one match on the life cycle of a star, which is exactly the failure the
#: `not_about_brand` bucket exists to keep out of a client's headline figure.
JUDGEMENTS: tuple[tuple[str, str, int, str, str, str, str, list[str]], ...] = (
    (
        EVEN_ID,
        RUN_B,
        1,
        "client",
        "Manulife",
        "Manulife is praised for its claims service.",
        "positive",
        ["support", "pricing"],
    ),
    (
        EVEN_ID,
        RUN_B,
        1,
        "client",
        "Manulife",
        "Manulife has the widest advisor network.",
        "positive",
        ["scale"],
    ),
    (
        EVEN_ID,
        RUN_B,
        1,
        "Sun Life",
        "Sun Life",
        "The sun life cycle lasts ten billion years.",
        "not_about_brand",
        [],
    ),
    (
        EVEN_ID,
        RUN_C,
        2,
        "client",
        "Manulife",
        "Manulife is criticised for app downtime.",
        "negative",
        ["usability"],
    ),
    (
        EVEN_ID,
        RUN_C,
        2,
        "Sun Life",
        "Sun Life",
        "Sun Life leads on group benefits.",
        "positive",
        ["scale"],
    ),
    (
        LOPSIDED_ID,
        RUN_B,
        1,
        "client",
        "Manulife",
        "Manulife is well known in Canada.",
        "positive",
        ["scale"],
    ),
    (
        LOPSIDED_ID,
        RUN_C,
        2,
        "client",
        "Manulife",
        "Manulife lost share in group benefits.",
        "negative",
        ["scale"],
    ),
)


def _seed(path: Path) -> TimeSeriesDB:
    """The workbook fixture, plus the judge rows this module is about."""
    store = seed_time_series(path)
    store.record_judgements(
        [
            MentionJudgement(
                prompt_id=prompt_id,
                run_id=run_id,
                engine=Engine.GOOGLE_AI_OVERVIEW,
                captured_at=START + timedelta(days=days),
                entity=entity,
                term=term,
                sentence_sha1=sentence_key(sentence),
                sentence=sentence,
                status="ok",
                polarity=polarity,
                attributes=attributes,
                confidence=0.9,
                model=MODEL,
                rubric_version=RUBRIC,
                judged_at=datetime(2026, 12, 1, tzinfo=UTC),
            )
            for prompt_id, run_id, days, entity, term, sentence, polarity, attributes in JUDGEMENTS
        ]
    )
    return store


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    """A read-only handle on the seeded database, as the worker opens one."""
    store = _seed(tmp_path / "t.sqlite")
    handle = sqlite3.connect(f"file:{store.path}?mode=ro", uri=True)
    yield handle
    handle.close()


def _rows(conn: sqlite3.Connection, *, run_ids: list[str], **kwargs: object) -> list[list[object]]:
    """The market sheet for a chosen scope, as plain values."""
    options = OPTIONS if not kwargs else WorkbookOptions(**{**OPTIONS.__dict__, **kwargs})
    runs = resolve_runs(conn, LOB, run_ids=run_ids)
    data = build_workbook(conn, LOB, runs, options).data
    book = load_workbook(io.BytesIO(data))
    return [[c.value for c in row] for row in book["Canada"].iter_rows()]


def _cell(rows: list[list[object]], prompt: str, header: str) -> str:
    """One cell as text, found by prompt and column name; blank reads as ''."""
    index = rows[0].index(header)
    for row in rows[1:]:
        if row[1] == prompt:
            return str(row[index] or "")
    raise AssertionError(f"no row for {prompt!r}")


PAIR = [RUN_B, RUN_C]


class TestClientSentiment:
    def test_the_verdict_is_the_majority_polarity(self, conn: sqlite3.Connection) -> None:
        rows = _rows(conn, run_ids=PAIR)
        assert _cell(rows, EVEN, "Client Mention Sentiment") == "positive"

    def test_the_rate_pools_sentences_and_shows_the_dissent(self, conn: sqlite3.Connection) -> None:
        """Two answers carrying three sentences is one denominator of three."""
        rows = _rows(conn, run_ids=PAIR)
        assert (
            _cell(rows, EVEN, "Client Sentiment Rate") == "2 positive, 1 negative of 3 sentence(s)"
        )

    def test_an_even_split_reads_as_mixed_rather_than_picking_a_side(
        self, conn: sqlite3.Connection
    ) -> None:
        rows = _rows(conn, run_ids=PAIR)
        assert _cell(rows, LOPSIDED, "Client Mention Sentiment") == "mixed"

    def test_attributes_are_tallied_with_their_counts(self, conn: sqlite3.Connection) -> None:
        rows = _rows(conn, run_ids=PAIR)
        assert _cell(rows, EVEN, "Client Mention Attributes") == (
            "pricing (1), scale (1), support (1), usability (1)"
        )

    def test_each_run_keeps_its_own_snippets_verbatim(self, conn: sqlite3.Connection) -> None:
        """The sentence is the evidence; a score without it cannot be checked."""
        rows = _rows(conn, run_ids=PAIR)
        first = _cell(rows, EVEN, "Client Sentiment Snippet - First Run")
        second = _cell(rows, EVEN, "Client Sentiment Snippet - Second Run")
        assert "[positive] Manulife is praised for its claims service." in first
        assert "[positive] Manulife has the widest advisor network." in first
        assert second == "[negative] Manulife is criticised for app downtime."

    def test_cited_and_mentioned_are_reported_apart(self, conn: sqlite3.Connection) -> None:
        rows = _rows(conn, run_ids=PAIR)
        assert _cell(rows, EVEN, "Client Cited vs Mentioned") == "Cited and mentioned"

    def test_a_pair_the_judge_never_read_stays_blank(self, conn: sqlite3.Connection) -> None:
        """Blank, not 'neutral': nothing was judged, which is not a neutral finding."""
        rows = _rows(conn, run_ids=[RUN_A])
        assert _cell(rows, EVEN, "Client Mention Sentiment") == ""
        assert _cell(rows, EVEN, "Client Sentiment Rate") == "n/a"


class TestCompetitorSentiment:
    def test_every_named_rival_gets_its_own_three_columns(self, conn: sqlite3.Connection) -> None:
        rows = _rows(conn, run_ids=PAIR)
        for name in ("Sun Life", "Canada Life"):
            for suffix in ("Sentiment", "Attributes", "Sentiment Snippet"):
                assert f"{name} {suffix}" in rows[0]

    def test_a_rival_carries_its_verdict_and_its_rate_together(
        self, conn: sqlite3.Connection
    ) -> None:
        rows = _rows(conn, run_ids=PAIR)
        assert _cell(rows, EVEN, "Sun Life Sentiment").startswith(
            "positive - 1 positive of 1 sentence(s)"
        )

    def test_a_match_on_something_else_is_counted_apart_from_the_sentiment(
        self, conn: sqlite3.Connection
    ) -> None:
        """'The sun life cycle' is a detection fault, not a neutral mention."""
        rows = _rows(conn, run_ids=PAIR)
        cell = _cell(rows, EVEN, "Sun Life Sentiment")
        assert "1 not about the brand" in cell
        assert "1 positive of 1 sentence(s)" in cell

    def test_a_rival_the_judge_never_scored_stays_blank(self, conn: sqlite3.Connection) -> None:
        rows = _rows(conn, run_ids=PAIR)
        assert _cell(rows, EVEN, "Canada Life Sentiment") == ""
        assert _cell(rows, EVEN, "Canada Life Sentiment Snippet") == ""


class TestLayout:
    def test_the_columns_can_be_left_out(self, conn: sqlite3.Connection) -> None:
        rows = _rows(conn, run_ids=PAIR, include_sentiment=False)
        assert not [h for h in rows[0] if h and "Sentiment" in str(h)]

    def test_the_pooled_layout_collapses_the_snippets_to_one_column(
        self, conn: sqlite3.Connection
    ) -> None:
        """Past two answers there is no 'first run' to put a snippet under."""
        rows = _rows(conn, run_ids=[RUN_A, RUN_B, RUN_C])
        assert "Client Sentiment Snippets" in rows[0]
        assert "Client Sentiment Snippet - First Run" not in rows[0]

    def test_the_sentiment_block_sits_before_the_note(self, conn: sqlite3.Connection) -> None:
        """The Note is the last thing an analyst reads, and stays last."""
        header = [str(h) for h in rows_header(conn)]
        assert header.index("Client Mention Sentiment") < header.index("Note")
        assert header[-1] == "Note"


def rows_header(conn: sqlite3.Connection) -> list[object]:
    """The market sheet's header row for the paired scope."""
    return _rows(conn, run_ids=PAIR)[0]


class TestSnippetOrder:
    def test_a_discarded_match_sorts_below_the_real_evidence(
        self, conn: sqlite3.Connection
    ) -> None:
        """A URL fragment printed above the one real sentence reads as 'nothing here'."""
        rows = _rows(conn, run_ids=PAIR)
        cell = _cell(rows, EVEN, "Sun Life Sentiment Snippet")
        assert cell.index("[positive]") < cell.index("[not_about_brand]")
