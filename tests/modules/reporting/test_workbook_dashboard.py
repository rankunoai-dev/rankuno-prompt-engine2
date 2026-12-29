"""The Dashboard sheet of the data workbook (ADR 0036).

The Dashboard is the Summary sheet drawn as charts, put in front of sheets a
client already has (ADR 0029). Three things are worth pinning:

* it changes nothing on those sheets, and it reads none of them by position;
* every figure a chart shows is a figure the Summary sheet prints, so the two
  cannot disagree, rounding included;
* what the project is not set up to count is left blank and undrawn, never
  written as a zero.
"""

from __future__ import annotations

import io
import re
import sqlite3
import zipfile
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, DoughnutChart
from openpyxl.utils.cell import range_boundaries
from openpyxl.worksheet.worksheet import Worksheet

from src.core.xlsx_charts import ENGINE_COLOR
from src.integrations.schemas import Citation, Engine
from src.modules.prompt_tracking.schemas import AnswerSample, MentionSnippet
from src.modules.prompt_tracking.time_series_db import TimeSeriesDB
from src.modules.reporting.workbook import (
    DASHBOARD_RIVALS,
    DASHBOARD_SHEET,
    GAP_ORDER,
    WorkbookOptions,
    build_workbook,
    highlight,
    resolve_runs,
)
from tests.modules.reporting.test_workbook import (
    EVEN_ID,
    LOB,
    LOPSIDED_ID,
    RUN_A,
    RUN_B,
    RUN_C,
    START,
    seed_time_series,
)

OPTIONS = WorkbookOptions(
    market="Canada",
    brand_terms=("Manulife",),
    client_domains=("manulife.ca",),
    competitor_names=("Sun Life",),
    competitor_domains=("sunlife.ca",),
)

CLIENT_URL = "https://www.manulife.ca/term-life"
RIVAL_URL = "https://www.sunlife.ca/term"
MEDIA_URL = "https://www.reddit.com/r/insurance"
OTHER_URL = "https://www.lifeguide.example/term"

#: Answers on three more platforms in the newest capture, written in an order
#: that is neither alphabetical nor the charts' own, so an order a test sees
#: was chosen by the sheet. (engine, prompt, urls cited, brands named).
MORE_PLATFORMS: tuple[tuple[Engine, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (Engine.GEMINI, EVEN_ID, (OTHER_URL,), ()),
    (Engine.GEMINI, LOPSIDED_ID, (CLIENT_URL, MEDIA_URL), ("client",)),
    (Engine.PERPLEXITY, EVEN_ID, (RIVAL_URL, MEDIA_URL), ("rival",)),
    (Engine.PERPLEXITY, LOPSIDED_ID, (RIVAL_URL,), ("rival",)),
    (Engine.CHATGPT_SEARCH, EVEN_ID, (RIVAL_URL, OTHER_URL), ("rival",)),
    (Engine.CHATGPT_SEARCH, LOPSIDED_ID, (CLIENT_URL, RIVAL_URL), ("client", "rival")),
)

MENTION = {
    "client": MentionSnippet(entity="client", term="Manulife", snippet="Manulife is an option."),
    "rival": MentionSnippet(entity="sunlife.ca", term="Sun Life", snippet="Sun Life leads here."),
}

IN_ORDER = ("Google AI Overview", "ChatGPT Search", "Perplexity", "Gemini")
IN_ORDER_ENGINES = ("GOOGLE_AI_OVERVIEW", "CHATGPT_SEARCH", "PERPLEXITY", "GEMINI")


def _add_platforms(store: TimeSeriesDB) -> None:
    """Give the newest capture answers on four platforms rather than one."""
    stamp = START + timedelta(days=2, hours=1)
    for index, (engine, prompt_id, urls, named) in enumerate(MORE_PLATFORMS):
        text = f"Answer {index}: " + " ".join(MENTION[n].snippet for n in named)
        store.record_samples(
            prompt_id,
            [
                AnswerSample(
                    prompt_id=prompt_id,
                    engine=engine,
                    model="test-model",
                    captured_at=stamp + timedelta(minutes=index),
                    web_triggered=True,
                    client_cited=CLIENT_URL in urls,
                    cited_domains=[u.split("/")[2] for u in urls],
                    answer_excerpt=text,
                    answer_text=text,
                    citation_links=[
                        Citation(url=url, domain=url.split("/")[2], position=i + 1)
                        for i, url in enumerate(urls)
                    ],
                    mention_detected=bool(named),
                    mentions=[MENTION[n] for n in named],
                )
            ],
            RUN_C,
        )


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """The module's usual database with four platforms in the newest capture."""
    store = seed_time_series(tmp_path / "t.sqlite")
    _add_platforms(store)
    handle = sqlite3.connect(f"file:{store.path}?mode=ro", uri=True)
    yield handle
    handle.close()


def _build(conn: sqlite3.Connection, options: WorkbookOptions = OPTIONS, **scope: Any) -> Workbook:
    runs = resolve_runs(conn, LOB, **(scope or {"run_ids": [RUN_C]}))
    return load_workbook(io.BytesIO(build_workbook(conn, LOB, runs, options).data))


def _with(**changes: Any) -> WorkbookOptions:
    return WorkbookOptions(**{**OPTIONS.__dict__, **changes})


def _rows(sheet: Worksheet) -> list[list[Any]]:
    return [[cell.value for cell in row] for row in sheet.iter_rows()]


def _block(sheet: Worksheet, title: str) -> tuple[list[Any], list[list[Any]]]:
    """The rows under the first row whose first cell starts with `title`.

    Returns that row and the rows below it down to the first blank one, which
    is how both the Summary and the Dashboard lay their small tables out.
    """
    rows = _rows(sheet)
    at = next(
        i for i, row in enumerate(rows) if isinstance(row[0], str) and row[0].startswith(title)
    )
    body: list[list[Any]] = []
    for row in rows[at + 1 :]:
        if row[0] in (None, ""):
            break
        body.append(row)
    return rows[at], body


def _table(sheet: Worksheet, title: str) -> tuple[list[Any], list[list[Any]]]:
    """A Dashboard table: its header row, and its rows cut to the header's width."""
    _, body = _block(sheet, title)
    header = [name for name in body[0] if name is not None]
    return header, [row[: len(header)] for row in body[1:]]


def _has(sheet: Worksheet, title: str) -> bool:
    return any(isinstance(row[0], str) and row[0].startswith(title) for row in _rows(sheet))


def _charts(book: Workbook) -> list[Any]:
    return list(book[DASHBOARD_SHEET]._charts)  # noqa: SLF001 - openpyxl keeps charts here


def _title(chart: Any) -> str:
    return "".join(run.t for p in chart.title.tx.rich.p for run in (p.r or []))


def _chart(book: Workbook, phrase: str) -> Any:
    return next(c for c in _charts(book) if phrase in _title(c))


def _cells(book: Workbook, formula: str) -> list[Any]:
    """The values a chart reference points at."""
    name, _, span = formula.rpartition("!")
    sheet = book[name.strip("'")]
    min_col, min_row, max_col, max_row = range_boundaries(span.replace("$", ""))
    return [
        sheet.cell(row=row, column=column).value
        for row in range(min_row, max_row + 1)
        for column in range(min_col, max_col + 1)
    ]


def _categories(book: Workbook, series: Any) -> list[Any]:
    source = series.cat.numRef or series.cat.strRef
    return _cells(book, source.f)


def _printed(count: Any, share: Any) -> str:
    """A count and a share as the Summary sheet prints the pair."""
    return f"{count} ({round(share * 100)}%)"


class TestPlacement:
    def test_it_is_the_first_sheet_and_the_rest_keep_their_order(
        self, conn: sqlite3.Connection
    ) -> None:
        book = _build(conn)
        assert book.sheetnames == [DASHBOARD_SHEET, "Summary", "Gap Analysis", "Canada", "Method"]

    def test_it_changes_nothing_on_the_sheets_already_in_client_hands(
        self, conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # ADR 0029: the layout is in client hands. The same build with the
        # dashboard switched off is the baseline every other sheet must equal,
        # header row, every cell, widths and frozen panes.
        scope: dict[str, Any] = {"run_ids": [RUN_A, RUN_B, RUN_C]}
        book = _build(conn, **scope)
        monkeypatch.setattr(
            "src.modules.reporting.workbook._write_dashboard_sheet", lambda *_, **__: None
        )
        before = _build(conn, **scope)

        assert DASHBOARD_SHEET not in before.sheetnames
        assert [n for n in book.sheetnames if n != DASHBOARD_SHEET] == before.sheetnames
        for name in before.sheetnames:
            was, now = before[name], book[name]
            assert _rows(now)[0] == _rows(was)[0], f"{name}: the header row moved"
            assert _rows(now) == _rows(was), f"{name}: a cell changed"
            assert now.freeze_panes == was.freeze_panes
            assert now.auto_filter.ref == was.auto_filter.ref
            assert {k: d.width for k, d in now.column_dimensions.items()} == {
                k: d.width for k, d in was.column_dimensions.items()
            }
            assert not now._charts, f"{name}: charts belong on the Dashboard"  # noqa: SLF001

    def test_it_goes_when_the_summary_it_draws_is_left_out(self, conn: sqlite3.Connection) -> None:
        # Without a Summary there is nothing printed for a chart to agree with,
        # and the first sheet stays the one a reader had before.
        book = _build(conn, _with(include_summary=False))
        assert DASHBOARD_SHEET not in book.sheetnames
        assert book.sheetnames[0] == "Gap Analysis"

    def test_it_does_not_need_the_gap_sheet(self, conn: sqlite3.Connection) -> None:
        book = _build(conn, _with(include_gap_analysis=False))
        assert book.sheetnames[:2] == [DASHBOARD_SHEET, "Summary"]
        assert len(_charts(book)) == 5  # noqa: PLR2004 - the five charts listed below


class TestCharts:
    def test_the_five_charts_are_drawn(self, conn: sqlite3.Connection) -> None:
        charts = _charts(_build(conn))
        assert [type(c) for c in charts] == [
            BarChart,
            DoughnutChart,
            BarChart,
            BarChart,
            BarChart,
        ]
        assert [_title(c) for c in charts] == [
            "Prompts where Manulife is cited or mentioned, by platform",
            "Who appears in each prompt x platform pair (8 pairs)",
            "Prompts where each brand is mentioned, by platform",
            "Prompts where each brand is cited, by platform",
            "Most cited domains: answers citing each, of 8 answers",
        ]

    def test_every_title_says_what_is_counted(self, conn: sqlite3.Connection) -> None:
        for chart in _charts(_build(conn)):
            assert re.search(r"\b(Prompts|pair|answers)\b", _title(chart)), _title(chart)

    def test_every_series_reads_cells_that_hold_its_figures(self, conn: sqlite3.Connection) -> None:
        book = _build(conn)
        for chart in _charts(book):
            assert chart.series, _title(chart)
            for series in chart.series:
                values = _cells(book, series.val.numRef.f)
                names = _categories(book, series)
                assert series.val.numRef.f.startswith(f"'{DASHBOARD_SHEET}'!")
                assert len(values) == len(names) > 0
                assert all(isinstance(name, str) and name for name in names)
                assert all(v is None or isinstance(v, int | float) for v in values)
                (name,) = _cells(book, series.tx.strRef.f)
                assert isinstance(name, str) and name, "a series nobody named"
            drawn = [v for s in chart.series for v in _cells(book, s.val.numRef.f)]
            assert any(v is not None for v in drawn), f"{_title(chart)}: nothing to draw"

    def test_a_rate_axis_runs_from_zero_to_a_hundred_percent(
        self, conn: sqlite3.Connection
    ) -> None:
        book = _build(conn)
        for chart in _charts(book):
            if not _title(chart).startswith("Prompts where"):
                continue
            scale = chart.y_axis.scaling
            assert (scale.min, scale.max) == (0, 1), _title(chart)
            assert chart.y_axis.numFmt.formatCode == "0%"
        ranked = _chart(book, "Most cited domains")
        assert ranked.y_axis.scaling.min == 0

    def test_platforms_keep_one_order_and_one_colour_each(self, conn: sqlite3.Connection) -> None:
        book = _build(conn)
        sheet = book[DASHBOARD_SHEET]
        _, reach = _table(sheet, "Prompts reached, by platform")
        assert [row[0] for row in reach[:-1]] == list(IN_ORDER)

        for verb in ("mentioned", "cited"):
            chart = _chart(book, f"each brand is {verb}")
            names = [_cells(book, s.tx.strRef.f)[0] for s in chart.series]
            assert names == list(IN_ORDER)
            assert [s.spPr.solidFill.srgbClr for s in chart.series] == [
                ENGINE_COLOR[engine] for engine in IN_ORDER_ENGINES
            ]

    def test_the_overall_row_is_listed_but_not_drawn(self, conn: sqlite3.Connection) -> None:
        # "Overall" is not a platform; a bar for it beside four platforms would
        # read as a fifth one.
        book = _build(conn)
        _, reach = _table(book[DASHBOARD_SHEET], "Prompts reached, by platform")
        assert str(reach[-1][0]).startswith("Overall")
        chart = _chart(book, "is cited or mentioned")
        assert _categories(book, chart.series[0]) == list(IN_ORDER)

    def test_a_domain_is_one_bar_in_its_owners_colour(self, conn: sqlite3.Connection) -> None:
        book = _build(conn)
        chart = _chart(book, "Most cited domains")
        owners = [_cells(book, s.tx.strRef.f)[0] for s in chart.series]
        assert owners == [
            "Client (Manulife)",
            "Tracked competitor",
            "Media / comparison site",
            "Third party",
        ]
        columns = [_cells(book, s.val.numRef.f) for s in chart.series]
        for bars in zip(*columns, strict=True):
            assert sum(v is not None for v in bars) == 1, "one domain, one owner, one bar"


class TestFigures:
    """Every figure on the Dashboard is one the Summary sheet prints."""

    def test_reach_is_the_summary_sheets_reach(self, conn: sqlite3.Connection) -> None:
        book = _build(conn)
        header, body = _block(book["Summary"], "Platform")
        printed = {row[0]: dict(zip(header, row, strict=True)) for row in body}
        _, reach = _table(book[DASHBOARD_SHEET], "Prompts reached, by platform")
        assert {row[0] for row in reach} == set(printed)
        for name, prompts, cited, cited_share, named, named_share in reach:
            assert prompts == printed[name]["Prompts"]
            assert _printed(cited, cited_share) == printed[name]["Manulife cited"]
            assert _printed(named, named_share) == printed[name]["Manulife mentioned"]

    def test_the_reach_is_not_the_same_on_every_platform(self, conn: sqlite3.Connection) -> None:
        # Guards the test above: equal columns would pass it with one figure
        # written everywhere.
        _, reach = _table(_build(conn)[DASHBOARD_SHEET], "Prompts reached, by platform")
        assert len({row[3] for row in reach}) > 1
        assert len({row[5] for row in reach}) > 1

    def test_the_parts_are_the_summary_sheets_buckets_and_one_whole(
        self, conn: sqlite3.Connection
    ) -> None:
        book = _build(conn)
        _, printed = _block(book["Summary"], "Gap breakdown")
        _, parts = _table(book[DASHBOARD_SHEET], "Gap breakdown")
        assert [row[0] for row in parts] == list(GAP_ORDER)
        assert [[n, c, f"{round(s * 100)}%"] for n, c, s in parts] == [r[:3] for r in printed]
        # A doughnut is only honest for parts of one whole: every pair, once.
        assert sum(count for _, count, _ in parts) == 8  # noqa: PLR2004 - 2 prompts x 4 platforms
        assert all(count > 0 for _, count, _ in parts), "the fixture fills all four buckets"

        doughnut = _chart(book, "prompt x platform pair")
        (ring,) = doughnut.series
        assert _cells(book, ring.val.numRef.f) == [count for _, count, _ in parts]
        assert _categories(book, ring) == list(GAP_ORDER)

    def test_each_brand_is_the_summary_sheets_column(self, conn: sqlite3.Connection) -> None:
        book = _build(conn)
        header, body = _block(book["Summary"], "Platform")
        printed = {row[0]: dict(zip(header, row, strict=True)) for row in body}
        overall = next(name for name in printed if str(name).startswith("Overall"))
        for verb in ("mentioned", "cited"):
            columns, rows = _table(
                book[DASHBOARD_SHEET], f"Prompts where each brand is {verb}, by platform"
            )
            assert columns == ["Brand", *IN_ORDER, "Overall"]
            assert [row[0] for row in rows] == ["Manulife", "Sun Life"]
            for brand, *shares in rows:
                for platform, share in zip(columns[1:], shares, strict=True):
                    row = printed[overall if platform == "Overall" else platform]
                    assert row[f"{brand} {verb}"].endswith(f"({round(share * 100)}%)")

    def test_the_cited_domains_are_the_summary_sheets_list(self, conn: sqlite3.Connection) -> None:
        book = _build(conn)
        _, printed = _block(book["Summary"], "Top cited domains")
        columns, rows = _table(book[DASHBOARD_SHEET], "Top cited domains")
        assert columns[:3] == ["Domain", "Answers citing", "Owner"]
        assert [row[:3] for row in rows] == [row[:3] for row in printed]
        for _, count, owner, *by_owner in rows:
            placed = dict(zip(columns[3:], by_owner, strict=True))
            assert placed[owner] == count
            assert [v for name, v in placed.items() if name != owner] == [None] * (len(placed) - 1)

    def test_a_percentage_is_a_whole_number_of_percent(self, conn: sqlite3.Connection) -> None:
        sheet = _build(conn, run_ids=[RUN_A, RUN_B, RUN_C])[DASHBOARD_SHEET]
        shares = [
            cell.value
            for row in sheet.iter_rows()
            for cell in row
            if cell.number_format == "0%" and cell.value is not None
        ]
        assert shares, "the dashboard should hold shares"
        for share in shares:
            assert 0 <= share <= 1
            assert abs(share * 100 - round(share * 100)) < 1e-9  # noqa: PLR2004 - float noise


class TestWhatIsNotCounted:
    """A figure nobody asked to count is a blank and no bar, never a zero."""

    def test_a_project_with_no_rivals_still_builds(self, conn: sqlite3.Connection) -> None:
        book = _build(conn, _with(competitor_names=(), competitor_domains=()))
        sheet = book[DASHBOARD_SHEET]
        assert [type(c) for c in _charts(book)] == [BarChart, DoughnutChart, BarChart]
        assert not _has(sheet, "Prompts where each brand")
        # With nobody to lose to, every pair is the client's or nobody's.
        _, parts = _table(sheet, "Gap breakdown")
        assert sum(count for _, count, _ in parts) == 8  # noqa: PLR2004 - every pair, once

    def test_rival_citations_nobody_counts_are_not_drawn(self, conn: sqlite3.Connection) -> None:
        book = _build(conn, _with(competitor_domains=()))
        sheet = book[DASHBOARD_SHEET]
        titles = [_title(c) for c in _charts(book)]
        assert "Prompts where each brand is mentioned, by platform" in titles
        assert not any("each brand is cited" in title for title in titles)
        assert not _has(sheet, "Prompts where each brand is cited")
        assert "No competitor domain is configured" in str(sheet["A3"].value)

    def test_an_uncounted_citation_is_a_blank_not_a_zero(self, conn: sqlite3.Connection) -> None:
        book = _build(conn, _with(client_domains=()))
        sheet = book[DASHBOARD_SHEET]
        _, reach = _table(sheet, "Prompts reached, by platform")
        assert {(row[2], row[3]) for row in reach} == {(None, None)}
        assert all(row[5] is not None for row in reach), "mentions are still counted"
        assert "No client domain is configured" in str(sheet["A3"].value)

        chart = _chart(book, "is cited or mentioned")
        (only,) = chart.series
        assert _cells(book, only.tx.strRef.f) == ["Manulife mentioned (% of prompts)"]
        # In the comparison the client's cited row is blank, the rival's is not.
        _, rows = _table(sheet, "Prompts where each brand is cited")
        assert set(rows[0][1:]) == {None}
        assert None not in rows[1][1:]

    def test_a_brand_nobody_can_count_draws_no_reach_chart(self, conn: sqlite3.Connection) -> None:
        book = _build(conn, _with(client_domains=(), brand_terms=()))
        titles = [_title(c) for c in _charts(book)]
        assert not any("is cited or mentioned" in title for title in titles)
        assert any("prompt x platform pair" in title for title in titles)

    def test_one_bucket_holding_every_pair_still_builds(self, tmp_path: Path) -> None:
        # No gap at all: in the newest capture of the plain fixture the client
        # is cited and named on both prompts and no rival appears. Three parts
        # are then a measured zero, which is written, and take no room.
        store = seed_time_series(tmp_path / "plain.sqlite")
        handle = sqlite3.connect(f"file:{store.path}?mode=ro", uri=True)
        try:
            book = _build(handle)
        finally:
            handle.close()
        _, parts = _table(book[DASHBOARD_SHEET], "Gap breakdown")
        assert sorted(count for _, count, _ in parts) == [0, 0, 0, 2]
        assert len(_charts(book)) == 5  # noqa: PLR2004 - nothing dropped for want of a gap

    def test_more_rivals_than_fit_are_cut_from_the_chart_not_the_table(
        self, conn: sqlite3.Connection
    ) -> None:
        extra = tuple(f"Rival {n:02d}" for n in range(1, DASHBOARD_RIVALS + 3))
        book = _build(conn, _with(competitor_names=("Sun Life", *extra)))
        _, rows = _table(book[DASHBOARD_SHEET], "Prompts where each brand is mentioned")
        assert [row[0] for row in rows][:2] == ["Manulife", "Sun Life"], "most mentioned first"
        assert len(rows) == len(extra) + 2

        chart = _chart(book, "each brand is mentioned")
        assert f"the {DASHBOARD_RIVALS} rivals mentioned most" in _title(chart)
        assert len(_categories(book, chart.series[0])) == DASHBOARD_RIVALS + 1

    def test_a_name_that_looks_like_a_formula_is_written_as_text(
        self, conn: sqlite3.Connection
    ) -> None:
        book = _build(conn, _with(competitor_names=("Sun Life", "=SUM(1,1)")))
        sheet = book[DASHBOARD_SHEET]
        assert not [c.coordinate for row in sheet.iter_rows() for c in row if c.data_type == "f"]
        _, rows = _table(sheet, "Prompts where each brand is mentioned")
        assert "'=SUM(1,1)" in [row[0] for row in rows]


def test_no_highlighted_cell_holds_a_run_of_whitespace_alone(tmp_path: Path) -> None:
    """Excel refuses the whole file over one such run (the SCIEX workbook, 2026-12-28)."""
    brand, rival = re.compile("Acme"), re.compile("Rival")
    texts = ["Acme Rival", "Acme\n\nRival beside", " Acme", "Acme  ", " \n Rival Acme \n"]
    book = Workbook()
    for row, text in enumerate(texts, start=1):
        value = highlight(text, brand, rival)
        assert str(value) == text
        book.active.cell(row=row, column=1).value = value
    path = tmp_path / "runs.xlsx"
    book.save(path)

    with zipfile.ZipFile(path) as archive:
        xml = archive.read("xl/worksheets/sheet1.xml").decode()
    runs = re.findall(r"<t( [^>]*)?>([^<]*)</t>", xml)
    assert len(runs) >= 8
    assert all(body.strip() for _, body in runs)
    assert all("preserve" in attrs for attrs, body in runs if body != body.strip())
