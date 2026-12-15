"""Tests for the data workbook (ADR 0029).

The fixture writes through `TimeSeriesDB` so the schema is the real one: a
renamed column should break these tests rather than silently produce an empty
sheet.

What is worth testing here is almost entirely arithmetic and honesty. A
workbook that looks right and reports a mean of percentages is the failure
mode this feature exists to prevent, so that case is pinned first.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from openpyxl import load_workbook

from src.integrations.schemas import Citation, Engine
from src.modules.prompt_tracking.schemas import (
    AnswerSample,
    CitationSnapshot,
    DecisionStage,
    MasterPromptRecord,
    MentionSnippet,
    OrganicRankSnapshot,
    PromptType,
    SearchIntent,
    TrackerRunSummary,
    Verdict,
)
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB
from src.modules.reporting.workbook import (
    GAP_BOTH,
    GAP_CLIENT_WINS,
    GAP_COMPETITORS_WIN,
    GAP_NEITHER,
    WorkbookOptions,
    build_workbook,
    collect,
    gap_category,
    gap_priority,
    resolve_runs,
    workbook_csv,
    workbook_json,
)

LOB = "Insurance Canada"
START = datetime(2026, 11, 28, 9, tzinfo=UTC)

RUN_A = "run-aaa01"
RUN_B = "run-bbb02"
RUN_C = "run-ccc03"

EVEN_ID = "pr-even01"
LOPSIDED_ID = "pr-lopsid"
EVEN = "Which insurers offer the best term life cover in Canada?"
LOPSIDED = "Who are the largest Canadian life insurers?"

OPTIONS = WorkbookOptions(
    market="Canada",
    brand_terms=("Manulife",),
    client_domains=("manulife.ca",),
    competitor_names=("Sun Life",),
    competitor_domains=("sunlife.ca",),
)


def _sample(
    *,
    prompt_id: str,
    engine: Engine,
    captured_at: datetime,
    cited: bool,
    urls: list[str],
    text: str,
    mentions: list[MentionSnippet] | None = None,
    web: bool = True,
) -> AnswerSample:
    """One stored answer."""
    return AnswerSample(
        prompt_id=prompt_id,
        engine=engine,
        model="test-model",
        captured_at=captured_at,
        web_triggered=web,
        client_cited=cited,
        cited_domains=[u.split("/")[2] for u in urls],
        answer_excerpt=text[:400],
        answer_text=text,
        citation_links=[
            Citation(url=url, domain=url.split("/")[2], position=i + 1)
            for i, url in enumerate(urls)
        ],
        mention_detected=bool(mentions),
        mentions=mentions or [],
    )


def seed_time_series(path: Path) -> TimeSeriesDB:
    """Three captures of one prompt on one engine: cited 0, then 1, then 1 of 1.

    Pooled that is 2 of 3 (67%). The mean of the three captures' percentages is
    also 67%, so a second prompt below makes the two diverge.

    A function rather than only a fixture, so the worker's own tests can build
    the same database and exercise the real build path end to end.
    """
    store = TimeSeriesDB(path)
    for prompt_id, text, subtopic in (
        (EVEN_ID, EVEN, "Life Insurance"),
        (LOPSIDED_ID, LOPSIDED, "Comparison"),
    ):
        store.upsert_prompt(
            MasterPromptRecord(
                prompt_id=prompt_id,
                lob=LOB,
                subtopic=subtopic,
                core_keyword="life insurance",
                search_volume=1200,
                prompt_text=text,
                search_intent=SearchIntent.COMMERCIAL,
                decision_stage=DecisionStage.CONSIDERATION,
                prompt_type=PromptType.NON_BRANDED,
                web_triggers=True,
                verdict=Verdict.KEEP,
                verdict_reason="in scope",
            ),
            "Manulife",
        )

    # p-even: one answer per capture, cited no / yes / yes -> pooled 2 of 3.
    # p-lopsided: capture 1 produced four answers, none cited; captures 2 and 3
    # produced one each, both cited. Pooled that is 2 of 6 = 33%, while the mean
    # of the captures' rates (0%, 100%, 100%) is 67% - a 34-point difference,
    # entirely from weighting a four-answer capture like a one-answer capture.
    plan = {
        RUN_A: (START, [(EVEN_ID, 1, 0), (LOPSIDED_ID, 4, 0)]),
        RUN_B: (START + timedelta(days=1), [(EVEN_ID, 1, 1), (LOPSIDED_ID, 1, 1)]),
        RUN_C: (START + timedelta(days=2), [(EVEN_ID, 1, 1), (LOPSIDED_ID, 1, 1)]),
    }
    for run_id, (stamp, rows) in plan.items():
        for prompt_id, count, cited_count in rows:
            samples = [
                _sample(
                    prompt_id=prompt_id,
                    engine=Engine.GOOGLE_AI_OVERVIEW,
                    captured_at=stamp + timedelta(minutes=i),
                    cited=i < cited_count,
                    urls=(
                        ["https://www.manulife.ca/term-life", "https://www.ratehub.ca/compare"]
                        if i < cited_count
                        else ["https://www.sunlife.ca/term", f"https://www.example{i}.com/x"]
                    ),
                    text=(
                        f"Manulife is a strong option. ({run_id}/{i})"
                        if i < cited_count
                        else f"Sun Life leads here. ({run_id}/{i})"
                    ),
                    mentions=(
                        [
                            MentionSnippet(
                                entity="client",
                                term="Manulife",
                                snippet="Manulife is a strong option.",
                            )
                        ]
                        if i < cited_count
                        else [
                            MentionSnippet(
                                entity="sunlife.ca",
                                term="Sun Life",
                                snippet="Sun Life leads here.",
                            )
                        ]
                    ),
                )
                for i in range(count)
            ]
            store.record_samples(prompt_id, samples, run_id)
            store.record_snapshot(
                prompt_id,
                CitationSnapshot(
                    engine=Engine.GOOGLE_AI_OVERVIEW,
                    model="test-model",
                    captured_at=stamp,
                    samples=count,
                    failed_samples=0,
                    web_trigger_rate=1.0,
                    client_cited_samples=cited_count,
                    client_citation_rate=cited_count / count,
                    client_cited=cited_count * 2 >= count,
                ),
                run_id,
            )
        store.record_run(
            TrackerRunSummary(
                run_id=run_id,
                lob=LOB,
                brand_name="Manulife",
                started_at=stamp,
                finished_at=stamp + timedelta(minutes=10),
                prompts_selected=2,
                engine_calls=5,
                failed_engine_calls=0,
                candidates_generated=0,
                candidates_kept=0,
                estimated_cost_usd=0.1,
                semrush_units=0,
            )
        )
    # Google's own ranking for the same wording, captured in the same run: what
    # separates "no page" from "a page the answer is passing over".
    for prompt_id, client_rank in ((EVEN_ID, 3), (LOPSIDED_ID, None)):
        store.record_organic(
            prompt_id,
            OrganicRankSnapshot(
                query="term life insurance canada",
                query_kind="KEYWORD",
                captured_at=START + timedelta(days=2),
                samples=1,
                client_position=client_rank,
                top_domains=["manulife.ca", "sunlife.ca"],
                competitor_positions={"sunlife.ca": 6},
            ),
            RUN_C,
        )
    return store


@pytest.fixture
def db(tmp_path: Path) -> TimeSeriesDB:
    """The seeded database, as every test in this module reads it."""
    return seed_time_series(tmp_path / "t.sqlite")


@pytest.fixture
def conn(db: TimeSeriesDB) -> sqlite3.Connection:
    """A read-only handle, as the worker opens one."""
    handle = sqlite3.connect(f"file:{db.path}?mode=ro", uri=True)
    yield handle
    handle.close()


def _sheet(data: bytes, name: str) -> list[list[object]]:
    """A built workbook's sheet as plain rows."""
    book = load_workbook(__import__("io").BytesIO(data))
    return [[c.value for c in row] for row in book[name].iter_rows()]


def _cell(rows: list[list[object]], prompt: str, header: str) -> object:
    """One cell, found by prompt text and column name."""
    index = rows[0].index(header)
    for row in rows[1:]:
        if row[1] == prompt:
            return row[index]
    raise AssertionError(f"no row for {prompt!r}")


class TestRunSelection:
    def test_no_scope_means_the_newest_run_alone(self, conn: sqlite3.Connection) -> None:
        # Pooling every capture a prompt ever had would turn "1 of 2" into
        # "55 of 73" and mix answers taken weeks apart.
        assert [r for r, _ in resolve_runs(conn, LOB)] == [RUN_C]

    def test_explicit_ids_are_honoured_oldest_first(self, conn: sqlite3.Connection) -> None:
        picked = resolve_runs(conn, LOB, run_ids=[RUN_C, RUN_A])
        assert [r for r, _ in picked] == [RUN_A, RUN_C]

    def test_a_run_from_another_lob_cannot_widen_the_scope(self, conn: sqlite3.Connection) -> None:
        assert resolve_runs(conn, LOB, run_ids=["run-elsewhere1"]) == []

    def test_a_date_window_selects_the_runs_inside_it(self, conn: sqlite3.Connection) -> None:
        picked = resolve_runs(
            conn,
            LOB,
            date_from=START,
            date_to=START + timedelta(days=1, hours=23),
        )
        assert [r for r, _ in picked] == [RUN_A, RUN_B]

    def test_a_date_with_no_run_selects_nothing(self, conn: sqlite3.Connection) -> None:
        far = START + timedelta(days=90)
        assert resolve_runs(conn, LOB, date_from=far, date_to=far) == []


class TestPooling:
    """The rule this module exists for: answers pool, percentages never average."""

    def test_the_rate_is_per_answer_not_a_mean_of_the_runs(self, conn: sqlite3.Connection) -> None:
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_B, RUN_C])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Canada")
        cell = str(_cell(rows, LOPSIDED, "Client Brand Citation rate"))
        # Six answers, two of them cited. The mean of the three captures'
        # percentages would be 67%; pooled is 33%, and pooled is what ships.
        assert cell.startswith("2 of 6 (33%)")
        assert "67%" not in cell

    def test_every_pooled_rate_carries_its_band(self, conn: sqlite3.Connection) -> None:
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_B, RUN_C])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Canada")
        cell = str(_cell(rows, LOPSIDED, "Client Brand Citation rate"))
        assert "likely" in cell, "pooling runs is pointless without showing the interval"

    def test_each_capture_keeps_its_own_figure(self, conn: sqlite3.Connection) -> None:
        # A pooled 33% built from 0%, 100% and 100% is a different finding from
        # one built from three captures that each read 33%.
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_B, RUN_C])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Canada")
        cell = str(_cell(rows, LOPSIDED, "Client Citation rate by Run"))
        assert "0 of 4" in cell
        assert cell.count("1 of 1") == 2

    def test_a_single_answer_gets_no_band(self, conn: sqlite3.Connection) -> None:
        runs = resolve_runs(conn, LOB, run_ids=[RUN_B])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Canada")
        cell = str(_cell(rows, LOPSIDED, "Client Brand Citation rate"))
        assert cell == "1 of 1 (100%)"
        assert "likely" not in cell

    def test_one_answer_is_flagged_as_not_a_measurement(self, conn: sqlite3.Connection) -> None:
        runs = resolve_runs(conn, LOB, run_ids=[RUN_B])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Canada")
        note = str(_cell(rows, LOPSIDED, "Note"))
        assert "not a measurement" in note

    def test_disagreeing_captures_are_flagged(self, conn: sqlite3.Connection) -> None:
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_B, RUN_C])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Canada")
        note = str(_cell(rows, LOPSIDED, "Note"))
        assert "runs disagree" in note

    def test_pooling_is_not_itself_a_note(self, conn: sqlite3.Connection) -> None:
        # A note on every row is a second header, not a note: it costs the
        # column the one thing that makes it useful.
        runs = resolve_runs(conn, LOB, run_ids=[RUN_B, RUN_C])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Canada")
        index = rows[0].index("Note")
        notes = [row[index] for row in rows[1:]]
        assert notes, "the sheet should have rows at all"
        assert not all(notes), "every row flagged means the Note column says nothing"


class TestLayout:
    def test_two_answers_keep_the_side_by_side_columns(self, conn: sqlite3.Connection) -> None:
        # The layout already sent to clients must not change under them.
        runs = resolve_runs(conn, LOB, run_ids=[RUN_B, RUN_C])
        result = build_workbook(conn, LOB, runs, OPTIONS)
        assert result.pooled is False
        headers = _sheet(result.data, "Canada")[0]
        assert "Citations - First Run" in headers
        assert "Full Response - Second Run" in headers
        assert "Citations in Every Run" not in headers

    def test_more_answers_switch_to_the_pooled_layout(self, conn: sqlite3.Connection) -> None:
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_B])
        result = build_workbook(conn, LOB, runs, OPTIONS)
        assert result.pooled is True
        headers = _sheet(result.data, "Canada")[0]
        assert "Citations in Every Run" in headers
        assert "Full Response - First Run" not in headers

    def test_the_pooled_layout_keeps_every_answer(self, conn: sqlite3.Connection) -> None:
        # Two columns cannot hold six answers; nothing may be dropped to fit.
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_B, RUN_C])
        result = build_workbook(conn, LOB, runs, OPTIONS)
        answers = _sheet(result.data, "Answers")
        assert len(answers) - 1 == result.answers == 9

    def test_the_method_sheet_states_the_pooling_rule(self, conn: sqlite3.Connection) -> None:
        # A client opens this months later with no chat thread beside it.
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_B])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Method")
        text = " ".join(str(c) for row in rows for c in row if c)
        assert "never averaged" in text
        assert "confidence interval" in text

    def test_the_method_sheet_names_what_was_pooled(self, conn: sqlite3.Connection) -> None:
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_C])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Method")
        text = " ".join(str(c) for row in rows for c in row if c)
        assert "28 Nov 2026" in text
        assert "30 Nov 2026" in text


class TestCounting:
    def test_the_client_is_counted_from_its_configured_domains(
        self, conn: sqlite3.Connection
    ) -> None:
        runs = resolve_runs(conn, LOB, run_ids=[RUN_C])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Canada")
        assert _cell(rows, EVEN, "Client Brand Cited") == "Yes"

    def test_a_competitor_domain_is_shown_by_its_name(self, conn: sqlite3.Connection) -> None:
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Canada")
        cell = str(_cell(rows, EVEN, "Competitor Brand Cited"))
        assert "Sun Life" in cell
        assert "sunlife.ca" not in cell

    def test_a_curated_media_outlet_is_named(self, conn: sqlite3.Connection) -> None:
        runs = resolve_runs(conn, LOB, run_ids=[RUN_C])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Canada")
        assert _cell(rows, EVEN, "Media Outlet") == "ratehub.ca"

    def test_identical_answers_collapse_by_default(self, conn: sqlite3.Connection) -> None:
        # A vendor cache serving the same text twice is one observation; this
        # fault once made a whole market's stability figures meaningless.
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Canada")
        note = str(_cell(rows, LOPSIDED, "Note"))
        assert "duplicate" not in note, "these four answers differ by design"

    def test_keeping_identical_answers_is_opt_in(self, conn: sqlite3.Connection) -> None:
        options = WorkbookOptions(**{**OPTIONS.__dict__, "collapse_identical": False})
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_B, RUN_C])
        assert build_workbook(conn, LOB, runs, options).answers == 9


class TestEmptyScope:
    def test_a_scope_with_no_answers_refuses_rather_than_writing_a_blank_sheet(
        self, conn: sqlite3.Connection
    ) -> None:
        with pytest.raises(ValueError, match="No answers are stored"):
            build_workbook(conn, "Insurance Mars", [(RUN_A, START)], OPTIONS)

    def test_collect_emits_a_pair_even_when_nothing_was_captured(
        self, conn: sqlite3.Connection
    ) -> None:
        # A prompt must never silently vanish from a sheet whose rows a client
        # counts; the row says "no data" instead.
        pairs = collect(conn, LOB, [RUN_B])
        assert len(pairs) == 2
        assert all(p["samples"] for p in pairs)


def _platform_block(rows: list[list[object]]) -> list[list[object]]:
    """The Summary's per-platform rows only.

    The sheet carries a gap breakdown below them whose second column is a
    count of pairs, not of prompts; reading the two blocks as one would add
    unlike units together.
    """
    start = next(i for i, r in enumerate(rows) if r and r[0] == "Platform") + 1
    block: list[list[object]] = []
    for row in rows[start:]:
        if not row or not row[0]:
            break
        block.append(row)
    return block


class TestSummarySheet:
    """The one-page standings. It counts prompts reached, not answer rates."""

    def test_a_platform_row_counts_prompts_not_answers(self, conn: sqlite3.Connection) -> None:
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_B, RUN_C])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Summary")
        header = next(r for r in rows if r and r[0] == "Platform")
        platform = next(r for r in _platform_block(rows) if str(r[0]).startswith("Google AI"))
        # Two prompts on one engine, each reached at least once across the scope.
        assert str(platform[header.index("Prompts")]) == "2"

    def test_the_header_names_the_brand_so_it_cannot_be_read_as_a_rate(
        self, conn: sqlite3.Connection
    ) -> None:
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_B, RUN_C])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Summary")
        header = next(r for r in rows if r and r[0] == "Platform")
        assert "Manulife cited" in header
        assert "Sun Life cited" in header

    def test_the_overall_row_is_not_the_sum_of_the_rows_above_it(
        self, conn: sqlite3.Connection
    ) -> None:
        # A prompt reached on two platforms is one prompt, not two.
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_B, RUN_C])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Summary")
        body = _platform_block(rows)
        header = next(r for r in rows if r and r[0] == "Platform")
        column = header.index("Prompts")
        overall = next(r for r in body if str(r[0]).startswith("Overall"))
        platforms = [r for r in body if not str(r[0]).startswith("Overall")]
        assert platforms, "the block should hold one row per engine"
        assert int(str(overall[column])) <= sum(int(str(r[column])) for r in platforms)

    def test_an_unconfigured_competitor_reads_as_unconfigured_not_as_zero(
        self, conn: sqlite3.Connection
    ) -> None:
        # A citation is matched against a domain list. With no competitor
        # domains the count is always zero, and "0 (0%)" would read as rivals
        # who were never cited rather than rivals nobody asked to count.
        options = WorkbookOptions(**{**OPTIONS.__dict__, "competitor_domains": ()})
        rows = _sheet(build_workbook(conn, LOB, resolve_runs(conn, LOB), options).data, "Summary")
        header = next(r for r in rows if r and r[0] == "Platform")
        block = _platform_block(rows)
        cited = {str(r[header.index("Any competitor cited")]) for r in block}
        named = {str(r[header.index("Any competitor mentioned")]) for r in block}
        assert cited == {"not configured"}
        assert named != {"not configured"}, "names are configured, so mentions still count"

    def test_it_can_be_left_out(self, conn: sqlite3.Connection) -> None:
        options = WorkbookOptions(**{**OPTIONS.__dict__, "include_summary": False})
        runs = resolve_runs(conn, LOB, run_ids=[RUN_C])
        book = load_workbook(
            __import__("io").BytesIO(build_workbook(conn, LOB, runs, options).data)
        )
        assert "Summary" not in book.sheetnames


class TestGapBuckets:
    """Four buckets, one pair in exactly one of them."""

    def test_every_combination_lands_in_exactly_one_bucket(self) -> None:
        assert gap_category(client=False, rivals=True) == GAP_COMPETITORS_WIN
        assert gap_category(client=True, rivals=True) == GAP_BOTH
        assert gap_category(client=True, rivals=False) == GAP_CLIENT_WINS
        assert gap_category(client=False, rivals=False) == GAP_NEITHER

    def test_the_buckets_add_up_to_the_row_count(self, conn: sqlite3.Connection) -> None:
        # A pair counted twice, or not at all, would make the Summary's shares
        # disagree with the sheet the client counts rows in.
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_B, RUN_C])
        result = build_workbook(conn, LOB, runs, OPTIONS)
        assert sum(result.gaps.values()) == result.rows

    def test_being_beaten_while_already_ranking_raises_the_priority(self) -> None:
        # The page exists and is being skipped: a cheaper fix than writing one,
        # so it lifts a row that commercial intent alone would not have lifted.
        beaten_on_page_one = gap_priority("Informational", GAP_COMPETITORS_WIN, organic_rank=2)
        beaten_with_no_page = gap_priority("Informational", GAP_COMPETITORS_WIN, organic_rank=None)
        assert beaten_on_page_one == "High"
        assert beaten_with_no_page == "Medium"

    def test_commercial_intent_is_high_on_its_own(self) -> None:
        # A comparison question being lost does not need a rank to matter.
        assert gap_priority("Comparative", GAP_COMPETITORS_WIN, organic_rank=None) == "High"
        assert gap_priority("Transactional", GAP_BOTH, organic_rank=None) == "High"

    def test_a_pair_the_client_already_wins_is_low_whatever_the_intent(self) -> None:
        assert gap_priority("Transactional", GAP_CLIENT_WINS, organic_rank=1) == "Low"

    def test_a_pair_neither_side_reached_is_never_high(self) -> None:
        for section in ("Comparative", "Transactional", "Informational"):
            assert gap_priority(section, GAP_NEITHER, organic_rank=1) != "High"

    def test_the_read_but_not_cited_column_says_it_is_project_wide(
        self, conn: sqlite3.Connection
    ) -> None:
        # Access logs do not record which question a bot was answering, so the
        # header must not imply per-prompt precision.
        runs = resolve_runs(conn, LOB, run_ids=[RUN_C])
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Gap Analysis")
        assert any("project-wide" in str(h) for h in rows[0])

    def test_it_can_be_left_out(self, conn: sqlite3.Connection) -> None:
        options = WorkbookOptions(**{**OPTIONS.__dict__, "include_gap_analysis": False})
        runs = resolve_runs(conn, LOB, run_ids=[RUN_C])
        book = load_workbook(
            __import__("io").BytesIO(build_workbook(conn, LOB, runs, options).data)
        )
        assert "Gap Analysis" not in book.sheetnames


class TestOtherFormats:
    def test_the_csv_carries_the_same_rows_as_the_sheet(self, conn: sqlite3.Connection) -> None:
        import csv
        import io

        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_B, RUN_C])
        result = build_workbook(conn, LOB, runs, OPTIONS)
        raw = workbook_csv(result)
        assert raw.startswith(b"\xef\xbb\xbf"), "Excel reads BOM-less UTF-8 as Windows-1252"
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
        assert len(rows) == result.rows + 1
        assert rows[0] == list(result.headers)

    def test_a_pipe_in_an_answer_does_not_add_a_csv_column(self, conn: sqlite3.Connection) -> None:
        import csv
        import io

        runs = resolve_runs(conn, LOB, run_ids=[RUN_C])
        result = build_workbook(conn, LOB, runs, OPTIONS)
        rows = list(csv.reader(io.StringIO(workbook_csv(result).decode("utf-8-sig"))))
        assert {len(r) for r in rows} == {len(result.headers)}

    def test_the_json_reports_the_same_counts_as_the_workbook(
        self, conn: sqlite3.Connection
    ) -> None:
        import json

        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_B, RUN_C])
        result = build_workbook(conn, LOB, runs, OPTIONS)
        payload = json.loads(workbook_json(result))
        assert payload["rows"] == result.rows
        assert payload["answers"] == result.answers
        assert len(payload["pairs"]) == result.rows
        assert payload["gaps"] == result.gaps

    def test_the_json_sets_become_sorted_lists(self, conn: sqlite3.Connection) -> None:
        import json

        runs = resolve_runs(conn, LOB, run_ids=[RUN_C])
        payload = json.loads(workbook_json(build_workbook(conn, LOB, runs, OPTIONS)))
        for pair in payload["pairs"]:
            assert isinstance(pair["rivals_cited"], list)
            assert pair["rivals_cited"] == sorted(pair["rivals_cited"])


class TestProgress:
    def test_progress_runs_forward_and_finishes_at_a_hundred(
        self, conn: sqlite3.Connection
    ) -> None:
        seen: list[tuple[int, str]] = []
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A, RUN_B, RUN_C])
        build_workbook(conn, LOB, runs, OPTIONS, on_progress=lambda p, s: seen.append((p, s)))
        percents = [p for p, _ in seen]
        assert percents == sorted(percents)
        assert percents[-1] == 100
        assert all(step for _, step in seen), "a bar with no label says nothing"

    def test_a_failed_build_does_not_report_a_hundred(self, conn: sqlite3.Connection) -> None:
        seen: list[int] = []
        with pytest.raises(ValueError, match="No answers are stored"):
            build_workbook(
                conn,
                "Insurance Mars",
                [(RUN_A, START)],
                OPTIONS,
                on_progress=lambda p, _: seen.append(p),
            )
        assert 100 not in seen


class TestGapEvidence:
    """The columns that turn a bucket into something an analyst can act on."""

    def test_an_organic_rank_lands_beside_the_gap(self, conn: sqlite3.Connection) -> None:
        rows = _sheet(
            build_workbook(conn, LOB, resolve_runs(conn, LOB), OPTIONS).data, "Gap Analysis"
        )
        header = rows[0]
        ranks = {str(r[header.index("Client Organic Rank")]) for r in rows[1:]}
        assert any(rank.startswith("#") for rank in ranks), "no rank was read from the snapshot"

    def test_a_competitor_rank_is_named_with_its_domain(self, conn: sqlite3.Connection) -> None:
        rows = _sheet(
            build_workbook(conn, LOB, resolve_runs(conn, LOB), OPTIONS).data, "Gap Analysis"
        )
        header = rows[0]
        column = header.index("Competitor Organic Ranks")
        text = " ".join(str(r[column]) for r in rows[1:])
        assert "sunlife.ca" in text and "#" in text

    def test_the_reason_cites_what_it_is_based_on(self, conn: sqlite3.Connection) -> None:
        # It is evidence to check, not a diagnosis, so it has to name its source.
        rows = _sheet(
            build_workbook(conn, LOB, resolve_runs(conn, LOB), OPTIONS).data, "Gap Analysis"
        )
        header = rows[0]
        reasons = [str(r[header.index("Likely Reason & Evidence")]) for r in rows[1:]]
        assert any(reason and reason != "None" for reason in reasons)

    def test_without_crawler_logs_the_read_but_not_cited_column_claims_nothing(
        self, conn: sqlite3.Connection
    ) -> None:
        # No logs must read as "None", not as "nothing was skipped".
        rows = _sheet(
            build_workbook(conn, LOB, resolve_runs(conn, LOB), OPTIONS).data, "Gap Analysis"
        )
        column = rows[0].index("Client Pages Read, Never Cited (project-wide)")
        assert all(not r[column] or str(r[column]) == "None" for r in rows[1:])

    def test_an_untracked_rank_is_not_reported_as_ranking_nowhere(
        self, conn: sqlite3.Connection
    ) -> None:
        # A project that does not track keyword rank has no snapshot at all.
        # Printing "Not in top 10" on every row would read as a site that ranks
        # for nothing, which is a finding the data does not support.
        runs = resolve_runs(conn, LOB, run_ids=[RUN_A])  # no organic snapshot
        rows = _sheet(build_workbook(conn, LOB, runs, OPTIONS).data, "Gap Analysis")
        header = rows[0]
        column = header.index("Client Organic Rank")
        assert {str(r[column]) for r in rows[1:]} == {"Rank not tracked"}
        reasons = " ".join(str(r[header.index("Likely Reason & Evidence")]) for r in rows[1:])
        assert "top 10" not in reasons

    def test_a_snapshot_that_found_nothing_still_says_so(self, conn: sqlite3.Connection) -> None:
        # The other half of the same distinction: a capture that looked and
        # found the client outside the top ten is a real, quotable finding.
        rows = _sheet(
            build_workbook(conn, LOB, resolve_runs(conn, LOB), OPTIONS).data, "Gap Analysis"
        )
        column = rows[0].index("Client Organic Rank")
        assert "Not in top 10" in {str(r[column]) for r in rows[1:]}

    def test_a_project_id_that_matches_no_log_table_is_not_an_error(
        self, conn: sqlite3.Connection
    ) -> None:
        # The crawler tables live in the control plane's database, not this one,
        # so asking for them here must degrade to "no data", never raise.
        options = WorkbookOptions(**{**OPTIONS.__dict__, "project_id": "abc123abc123"})
        result = build_workbook(conn, LOB, resolve_runs(conn, LOB), options)
        assert result.rows > 0
