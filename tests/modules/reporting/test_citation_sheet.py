"""The workbook's "Citation types" sheet (ADR 0037): the page's figures, as numbers."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from src.modules.reporting.citation_sheet import (
    SHEET_TITLE,
    citation_sheet_loader,
    write_citation_sheet,
)
from src.modules.reporting.visibility import (
    Enrichment,
    VisibilityCitationMix,
    VisibilityPageType,
    build_overview,
    citation_mix_for_runs,
)
from src.modules.reporting.workbook import WorkbookOptions, build_workbook
from tests.modules.reporting.test_citation_mix import (
    ANSWERS,
    AT,
    CLIENT,
    LOB,
    NORTHWIND,
    RUN,
    UNKNOWN_KEY,
    market,
)

GRID_TOP = 6  # a title, three notes, a blank row
OWNERS = ["All citations", "Acme", "Northwind Labs", "Rival", "Third parties"]


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = market(tmp_path / "sheet.sqlite", ANSWERS)
    yield connection
    connection.close()


@pytest.fixture
def mix(conn: sqlite3.Connection) -> list[VisibilityCitationMix]:
    return citation_mix_for_runs(conn, CLIENT, [RUN], enrichment=Enrichment(decisions=[NORTHWIND]))


def sheet_of(rows: list[VisibilityCitationMix]) -> Worksheet:
    """The sheet as a reader opens it: written, saved and loaded again."""
    workbook = Workbook()
    write_citation_sheet(workbook, rows)
    buffer = BytesIO()
    workbook.save(buffer)
    return load_workbook(BytesIO(buffer.getvalue()))[SHEET_TITLE]


def grid(sheet: Worksheet) -> tuple[list[str], dict[str, dict[str, Any]]]:
    """The first block: its headings, and each owner's cells by heading."""
    headings = [c.value for c in sheet[GRID_TOP] if c.value is not None]
    rows: dict[str, dict[str, Any]] = {}
    line = GRID_TOP + 1
    while sheet.cell(row=line, column=1).value:
        cells = [sheet.cell(row=line, column=i).value for i in range(1, len(headings) + 1)]
        rows[str(cells[0])] = dict(zip(headings, cells, strict=True))
        line += 1
    return headings, rows


def test_the_runs_of_a_period_give_the_figures_the_page_shows(
    conn: sqlite3.Connection, mix: list[VisibilityCitationMix]
) -> None:
    page = build_overview(conn, CLIENT, period="all", enrichment=Enrichment(decisions=[NORTHWIND]))
    assert mix == page.citation_mix
    assert [row.name for row in mix] == OWNERS
    assert citation_mix_for_runs(conn, CLIENT, []) == []
    assert citation_mix_for_runs(conn, CLIENT, ["no-such-run"]) == []


def test_the_grid_has_a_row_per_owner_and_a_share_per_kind(
    mix: list[VisibilityCitationMix],
) -> None:
    headings, rows = grid(sheet_of(mix))
    assert headings[:4] == ["Owner", "Whose page", "Citations", "Pages"]
    assert headings[-1] == "Not classified"  # never among the kinds
    assert headings[4] == "Product / service page"  # the most cited kind comes first
    assert list(rows) == OWNERS
    assert [rows[name]["Whose page"] for name in OWNERS] == [
        "All",
        "Client",
        "Competitor",
        "Competitor",
        "Third party",
    ]
    assert [rows[name]["Citations"] for name in OWNERS] == [10, 3, 1, 1, 5]
    assert rows["Acme"]["Product / service page"] == pytest.approx(2 / 3, abs=1e-4)
    assert rows["Acme"]["Blog / article"] == pytest.approx(1 / 3, abs=1e-4)
    assert rows["Acme"]["Not classified"] is None  # blank, not 0%
    assert rows["Third parties"]["Not classified"] == pytest.approx(0.4)
    for name in OWNERS:
        shares = [v for k, v in rows[name].items() if k not in headings[:4] and v is not None]
        assert sum(shares) == pytest.approx(1.0, abs=1e-3)


def test_shares_are_numbers_a_reader_can_sort_and_chart(mix: list[VisibilityCitationMix]) -> None:
    sheet = sheet_of(mix)
    share = sheet.cell(row=GRID_TOP + 1, column=5)
    assert isinstance(share.value, float)
    assert share.number_format == "0.0%"
    assert isinstance(sheet.cell(row=GRID_TOP + 1, column=3).value, int)


def test_the_detail_block_lists_every_kind_seen_with_its_pages(
    mix: list[VisibilityCitationMix],
) -> None:
    sheet = sheet_of(mix)
    start = GRID_TOP + len(mix) + 3
    assert [c.value for c in sheet[start]][:7] == [
        "Owner",
        "Whose page",
        "Kind of page",
        "Citations",
        "Share of owner's citations",
        "Pages",
        "Most-cited pages",
    ]
    detail = [
        [c.value for c in row[:7]] for row in sheet.iter_rows(min_row=start + 1) if row[0].value
    ]
    assert len(detail) == sum(len(row.types) for row in mix)
    assert sum(r[3] for r in detail if r[0] == "All citations") == 10  # noqa: PLR2004
    unfiled = next(r for r in detail if r[0] == "Third parties" and r[2] == "Not classified")
    assert unfiled[3:] == [2, pytest.approx(0.4), 1, UNKNOWN_KEY]
    assert sheet.auto_filter.ref == f"A{start}:G{start + len(detail)}"


def test_a_name_or_address_from_the_web_cannot_run_as_a_formula() -> None:
    hostile = VisibilityCitationMix(
        owner="competitor",
        name='=HYPERLINK("http://evil.example","Rival")',
        citations=1,
        pages=1,
        answers=1,
        types=[
            VisibilityPageType(
                page_type="other",
                label="Other",
                citations=1,
                pages=1,
                share=1.0,
                examples=["-2+3.example/x", "@sum.example/y"],
            )
        ],
    )
    sheet = sheet_of([hostile])
    values = [c.value for row in sheet.iter_rows() for c in row if isinstance(c.value, str)]
    assert not [v for v in values if v.startswith(("=", "+", "-", "@"))]
    assert any(v.startswith("'=HYPERLINK") for v in values)
    assert any(v.startswith("'-2+3.example/x") for v in values)
    assert {c.data_type for row in sheet.iter_rows() for c in row if c.value} <= {"s", "n"}


def test_a_scope_with_no_link_says_so() -> None:
    sheet = sheet_of([])
    assert sheet.cell(row=GRID_TOP, column=1).value == "No answer in these runs links to a page."


def test_the_sheet_sits_before_method_in_the_data_workbook(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    options = WorkbookOptions(
        market="Widgets",
        brand_terms=("Acme",),
        client_domains=("acme.com",),
        competitor_names=("Rival",),
        competitor_domains=("rival.com",),
    )
    sheets = citation_sheet_loader(tmp_path / "sheet.sqlite")("proj0001", CLIENT, True)
    runs = [(RUN, AT)]
    plain = build_workbook(conn, LOB, runs, options)
    result = build_workbook(conn, LOB, runs, options, extra_sheets=sheets(conn, runs))
    before = load_workbook(BytesIO(plain.data)).sheetnames
    book = load_workbook(BytesIO(result.data))
    assert SHEET_TITLE not in before
    assert book.sheetnames == [*before[:-1], SHEET_TITLE, "Method"]
    _, rows = grid(book[SHEET_TITLE])
    # No ruling is stored for this project, so Northwind Labs is a third party here.
    assert list(rows) == ["All citations", "Acme", "Rival", "Third parties"]
    assert rows["All citations"]["Citations"] == 10  # noqa: PLR2004
    assert (result.rows, result.answers) == (plain.rows, plain.answers)
