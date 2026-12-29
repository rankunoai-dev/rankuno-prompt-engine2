"""The data workbook's "Citation types" sheet (ADR 0037).

What kinds of page the engines cite, split by who owns the page: everything,
the client's own site, each competitor's, and everybody else's. The figures are
`visibility.citation_mix_for_runs` over the workbook's own runs, so this sheet
and the Visibility page count one run the same way.

The sheet has two blocks. The first is a grid a reader can take in at once:
one row per owner, one column per kind, each cell that kind's share of the
owner's citations. The second is the same figures one row per owner and kind,
with counts and example pages, for filtering and for checking a share by hand.

Shares are stored as numbers formatted as percentages, not as text, so a reader
can sort, chart and sum them. A kind an owner has no citation of is left blank
rather than printed as 0%, which keeps the grid readable; the detail block lists
only what was seen.

`workbook.py` knows nothing of this module. It accepts sheet writers, and the
control plane passes this one, because only the control plane knows the
project's rivals and the brands an analyst accepted.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Final

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from src.modules.enrichment.store import EnrichmentStore
from src.modules.prompt_tracking.schemas import ClientProfile
from src.modules.reporting.visibility import (
    UNCLASSIFIED,
    VisibilityCitationMix,
    citation_mix_for_runs,
)
from src.modules.reporting.visibility_inputs import load_enrichment
from src.modules.reporting.workbook import CELL_LIMIT
from src.modules.research.store import ResearchStore

__all__ = ["SHEET_TITLE", "SheetWriter", "citation_sheet_loader", "write_citation_sheet"]

SHEET_TITLE: Final = "Citation types"
SheetWriter = Callable[[Workbook], None]
SheetLoader = Callable[[sqlite3.Connection, Sequence[tuple[str, datetime]]], Sequence[SheetWriter]]

_HEADER_FILL: Final = "1F4E79"  # the workbook's heading colour
_OWNER_LABELS: Final = {
    "all": "All",
    "client": "Client",
    "competitor": "Competitor",
    "third_party": "Third party",
}
_PERCENT: Final = "0.0%"
_GRID_LEAD: Final = (("Owner", 30), ("Whose page", 16), ("Citations", 11), ("Pages", 9))
_DETAIL: Final = (
    "Owner",
    "Whose page",
    "Kind of page",
    "Citations",
    "Share of owner's citations",
    "Pages",
    "Most-cited pages",
)
_NOTES: Final = (
    "A citation is one page linked in one answer: a page linked twice in an answer counts "
    "once, the same page in two answers counts twice.",
    "Each share is of that owner's own citations, so every row of the grid adds up to 100%.",
    "A page's kind comes from its address and title. 'Not classified' means they do not say; "
    "it is never a guess and it is not 'Other'.",
)
# Spreadsheet programs run a cell that begins with one of these as a formula.
_FORMULA_LEAD: Final = ("=", "+", "-", "@", "\t", "\r")


def _inert(text: str) -> str:
    """`text` as a cell that is read, not run: addresses and brand names come from the web."""
    clipped = text[:CELL_LIMIT]
    return "'" + clipped if clipped.startswith(_FORMULA_LEAD) else clipped


def _heading(sheet: Worksheet, row: int, names: Sequence[str]) -> None:
    for column, name in enumerate(names, start=1):
        cell = sheet.cell(row=row, column=column, value=name)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=_HEADER_FILL)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.row_dimensions[row].height = 42


def write_citation_sheet(workbook: Workbook, mix: Sequence[VisibilityCitationMix]) -> None:
    """Add the sheet to `workbook`. With no citation in scope the sheet says so."""
    sheet = workbook.create_sheet(title=SHEET_TITLE)
    sheet.cell(row=1, column=1, value="Kinds of page cited, by who owns the page").font = Font(
        bold=True, size=13
    )
    for offset, note in enumerate(_NOTES, start=2):
        sheet.cell(row=offset, column=1, value=note)
    top = len(_NOTES) + 3
    if not mix:
        sheet.cell(row=top, column=1, value="No answer in these runs links to a page.")
        sheet.column_dimensions["A"].width = 60
        return

    # Columns in the order of the first row (all citations): most cited first, the
    # unfiled last. A kind only some owner has still gets its column.
    kinds: dict[str, str] = {t.page_type: t.label for t in mix[0].types}
    for row in mix[1:]:
        for seen in row.types:
            kinds.setdefault(seen.page_type, seen.label)
    order = sorted(kinds, key=lambda k: k == UNCLASSIFIED)  # stable: keeps first-row order
    _heading(sheet, top, [*(name for name, _ in _GRID_LEAD), *(kinds[k] for k in order)])
    for column, (_, width) in enumerate(_GRID_LEAD, start=1):
        sheet.column_dimensions[get_column_letter(column)].width = width
    for column in range(len(_GRID_LEAD) + 1, len(_GRID_LEAD) + len(order) + 1):
        sheet.column_dimensions[get_column_letter(column)].width = 15
    for offset, row in enumerate(mix, start=top + 1):
        shares = {t.page_type: t.share for t in row.types}
        sheet.cell(row=offset, column=1, value=_inert(row.name))
        sheet.cell(row=offset, column=2, value=_OWNER_LABELS[row.owner])
        sheet.cell(row=offset, column=3, value=row.citations)
        sheet.cell(row=offset, column=4, value=row.pages)
        for column, kind in enumerate(order, start=len(_GRID_LEAD) + 1):
            if kind in shares:
                cell = sheet.cell(row=offset, column=column, value=shares[kind])
                cell.number_format = _PERCENT
    sheet.freeze_panes = sheet.cell(row=top + 1, column=2)

    detail = top + len(mix) + 3
    sheet.cell(row=detail - 1, column=1, value="The same figures, one row per kind").font = Font(
        bold=True
    )
    _heading(sheet, detail, _DETAIL)
    line = detail
    for row in mix:
        for entry in row.types:
            line += 1
            sheet.cell(row=line, column=1, value=_inert(row.name))
            sheet.cell(row=line, column=2, value=_OWNER_LABELS[row.owner])
            sheet.cell(row=line, column=3, value=entry.label)
            sheet.cell(row=line, column=4, value=entry.citations)
            sheet.cell(row=line, column=5, value=entry.share).number_format = _PERCENT
            sheet.cell(row=line, column=6, value=entry.pages)
            sheet.cell(
                row=line, column=7, value=_inert("\n".join(entry.examples))
            ).alignment = Alignment(vertical="top", wrap_text=True)
    sheet.auto_filter.ref = f"A{detail}:{get_column_letter(len(_DETAIL))}{line}"


def citation_sheet_loader(
    db_path: Path,
) -> Callable[[str, ClientProfile, bool], SheetLoader]:
    """Build the function the control plane hands to a workbook build.

    Called once at start-up: opening the two stores creates their tables, and a
    report build, which reads the database read-only, must not be the thing
    that changes the schema.
    """
    research = ResearchStore(db_path)
    vendor = EnrichmentStore(db_path)

    def for_project(
        project_id: str, client: ClientProfile, collapse_identical: bool
    ) -> SheetLoader:
        def sheets(
            conn: sqlite3.Connection, runs: Sequence[tuple[str, datetime]]
        ) -> Sequence[SheetWriter]:
            mix = citation_mix_for_runs(
                conn,
                client,
                [run_id for run_id, _ in runs],
                collapse_identical=collapse_identical,
                enrichment=load_enrichment(
                    conn, research, project_id=project_id, lob=client.lob, vendor=vendor
                ),
            )
            return [lambda workbook: write_citation_sheet(workbook, mix)]

        return sheets

    return for_project
