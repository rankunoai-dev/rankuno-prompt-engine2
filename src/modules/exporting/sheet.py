"""An export document as an Excel workbook (ADR 0038).

The workbook is the complete copy: every column, every row, real numbers and
real dates. A first sheet says what the file is and links to the others; each
table then has a sheet of its own, with a filter on its header row and, where
the screen drew a chart, a native chart that reads those cells.
"""

from __future__ import annotations

import io
import re
from typing import Any, Final

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

from src.core.branding import contrasting_ink
from src.modules.exporting.flat import FlatColumn, flat_columns, number_format, raw_value
from src.modules.exporting.layout import Dress, chart_data
from src.modules.exporting.schemas import (
    ChartBlock,
    Column,
    ColumnKind,
    ExportDocument,
    FiguresBlock,
    HeadingBlock,
    ProseBlock,
    Rate,
    TableBlock,
)
from src.modules.exporting.sheet_chart import add_sheet_chart
from src.modules.exporting.values import clean, printed, safe_url

__all__ = ["render_xlsx"]

_LIMIT: Final = 32_000
_LINKS: Final = 60_000
"""Excel refuses a sheet with more than 65,530 live links."""


def _put(cell: Any, value: Any) -> None:
    """Write a value a spreadsheet will show, never run.

    openpyxl reads a leading `=` as a formula. Marking the cell as text keeps
    the words exactly as captured without letting Excel evaluate them.
    """
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"


class _Book:
    """The workbook being written."""

    def __init__(self, document: ExportDocument, dress: Dress) -> None:
        self.source, self.dress = document, dress
        self.book: Any = Workbook()
        self.cover: Any = self.book.active
        self.cover.title = "About this file"
        self.names = {"about this file"}
        self.links = 0
        self.row = 1
        colour = dress.brand.primary_colour.lstrip("#").upper()
        self.fill = PatternFill("solid", start_color=colour)
        ink = contrasting_ink(dress.brand.primary_colour).lstrip("#").upper()
        self.head_font = Font(bold=True, color=ink)

    def sheet_name(self, title: str) -> str:
        """A name Excel accepts, unique in the file."""
        base = re.sub(r"[\[\]:*?/\\']", " ", clean(title)).strip()[:31].strip() or "Table"
        name, count = base, 2
        while name.lower() in self.names:
            tail = f" {count}"
            name, count = base[: 31 - len(tail)] + tail, count + 1
        self.names.add(name.lower())
        return name

    def line(self, *values: Any, bold: bool = False, size: int = 11) -> None:
        """One line of the first sheet."""
        for at, value in enumerate(values, start=1):
            cell = self.cover.cell(row=self.row, column=at)
            _put(cell, value)
            cell.font = Font(bold=bold and at == 1, size=size)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        self.row += 1

    def opening(self) -> None:
        """What the file is, what was selected, what to know before quoting it."""
        source, dress = self.source, self.dress
        self.cover.page_setup.orientation = "landscape"
        self.cover.page_setup.fitToWidth, self.cover.page_setup.fitToHeight = 1, 0
        self.cover.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        self.cover.column_dimensions["A"].width = 34
        self.cover.column_dimensions["B"].width = 70
        self.cover.column_dimensions["C"].width = 60
        self.line(clean(source.title), bold=True, size=16)
        if source.internal:
            self.line("INTERNAL, NOT FOR CLIENTS", bold=True)
        if dress.client:
            self.line("Client", clean(dress.client), bold=True)
        if source.subtitle:
            self.line("About", clean(source.subtitle), bold=True)
        for item in source.scope:
            self.line(clean(item.label), clean(item.value), bold=True)
        self.line("File made", f"{dress.made_at:%Y-%m-%d %H:%M} UTC", bold=True)
        self.line("Blank cells", "Not measured. A blank is never a zero.", bold=True)
        for index, note in enumerate(source.notes):
            self.line("Before quoting these figures" if not index else None, clean(note), bold=True)
        self.row += 1

    def figures(self, block: FiguresBlock) -> None:
        """Headline numbers, as numbers, on the first sheet."""
        self.line(clean(block.title), bold=True, size=13)
        for item in block.items:
            column = Column(title=item.label, kind=item.kind, decimals=item.decimals)
            value = item.value
            shown: Any = raw_value(value, column)
            note = clean(item.note or "")
            if isinstance(value, Rate):
                shown = value.rate
                note = " · ".join(
                    t for t in (printed(value, column).replace("\n", ", "), note) if t
                )
            self.line(clean(item.label), shown, note or None)
            cell = self.cover.cell(row=self.row - 1, column=2)
            kind = "percent" if item.kind is ColumnKind.RATE else item.kind.value
            cell.number_format = number_format(kind, item.decimals)
            cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        if block.note:
            self.line(None, clean(block.note))
        self.row += 1

    def prose(self, block: ProseBlock) -> None:
        """Running text, one paragraph to a row."""
        if block.title:
            self.line(clean(block.title), bold=True, size=13)
        for text in block.paragraphs:
            if text.strip():
                self.line(None, clean(text)[:_LIMIT])
        self.row += 1

    def table(self, table: TableBlock, chart: ChartBlock | None = None) -> None:
        """One sheet for one table, and a line on the first sheet that leads to it."""
        name = self.sheet_name(table.title)
        held, total = len(table.rows), table.total_rows
        size = f"{held:,} rows" if not total or total <= held else f"{held:,} of {total:,} rows"
        self.line(name, clean(table.title), size)
        link = self.cover.cell(row=self.row - 1, column=1)
        link.hyperlink = f"#'{name}'!A1"
        link.font = Font(color="1C5FB0", underline="single")
        sheet = self.book.create_sheet(name)
        _put(sheet["A1"], clean(table.title))
        sheet["A1"].font = Font(bold=True, size=14)
        top = 2
        for text in (table.basis, table.note, table.empty if not table.rows else None):
            if text:
                _put(sheet.cell(row=top, column=1), clean(text))
                sheet.cell(row=top, column=1).font = Font(color="5B6472")
                top += 1
        head = top + 1
        columns = flat_columns(table)
        self._header(sheet, columns, table.columns, head)
        widths = [len(c.title) + 4 for c in columns]
        for at, row in enumerate(table.rows, start=head + 1):
            for index, column in enumerate(columns):
                value = column.read(row, table.columns)
                if value is None:
                    continue
                cell = sheet.cell(row=at, column=index + 1)
                self._value(cell, value, column)
                longest = max((len(t) for t in str(value).split("\n")), default=0)
                widths[index] = max(widths[index], min(longest + 2, 70))
        for index, width in enumerate(widths, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = min(max(width, 10), 70)
        sheet.freeze_panes = sheet.cell(row=head + 1, column=2 if len(columns) > 3 else 1)  # noqa: PLR2004
        if table.rows:
            last = f"{get_column_letter(len(columns))}{head + held}"
            sheet.auto_filter.ref = f"A{head}:{last}"
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0
        sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
        sheet.print_title_rows = f"{head}:{head}"
        data = chart_data(chart, paper=False) if chart else None
        if chart is not None and data is not None:
            add_sheet_chart(sheet, chart, data, columns, head)

    def _header(
        self, sheet: Any, columns: list[FlatColumn], given: list[Column], head: int
    ) -> None:
        for index, column in enumerate(columns, start=1):
            cell = sheet.cell(row=head, column=index)
            _put(cell, clean(column.title))
            note = given[column.source].note
            if note:
                cell.comment = Comment(clean(note), "Export", width=260, height=90)
            cell.fill, cell.font = self.fill, self.head_font
            cell.alignment = Alignment(wrap_text=True, vertical="center")

    def _value(self, cell: Any, value: Any, column: FlatColumn) -> None:
        _put(cell, value)
        if not isinstance(value, str):
            cell.number_format = number_format(column.kind, column.decimals)
            cell.alignment = Alignment(vertical="top")
            return
        cell.alignment = Alignment(vertical="top", wrap_text=len(value) > 60 or "\n" in value)  # noqa: PLR2004
        if column.kind == "link" and self.links < _LINKS:
            target = safe_url(value)
            if target:
                self.links += 1
                cell.hyperlink = target
                cell.font = Font(color="1C5FB0", underline="single")


def render_xlsx(document: ExportDocument, dress: Dress) -> bytes:
    """The document as .xlsx bytes."""
    book = _Book(document, dress)
    book.opening()
    for block in document.blocks:
        if isinstance(block, HeadingBlock):
            book.line(clean(block.title), clean(block.intro or "") or None, bold=True, size=14)
        elif isinstance(block, FiguresBlock):
            book.figures(block)
        elif isinstance(block, ProseBlock):
            book.prose(block)
        elif isinstance(block, ChartBlock):
            book.table(block.table, block)
        else:
            book.table(block)
    buffer = io.BytesIO()
    book.book.save(buffer)
    return buffer.getvalue()
