"""An export document as a CSV file (ADR 0038)."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator
from typing import Any

from src.modules.exporting.flat import flat_columns
from src.modules.exporting.schemas import (
    ChartBlock,
    Column,
    ExportDocument,
    FiguresBlock,
    ProseBlock,
    TableBlock,
)
from src.modules.exporting.values import clean, printed

__all__ = ["render_csv"]


def _inert(value: Any) -> str:
    """A CSV field no spreadsheet will run. CSV has no way to mark a cell as text."""
    if value is None:
        return ""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return str(value)


def _csv_rows(document: ExportDocument) -> Iterator[list[Any]]:
    tables = [
        b.table if isinstance(b, ChartBlock) else b
        for b in document.blocks
        if isinstance(b, TableBlock | ChartBlock)
    ]
    alone = len(document.blocks) == 1 and len(tables) == 1
    for block in document.blocks:
        table = block.table if isinstance(block, ChartBlock) else block
        if isinstance(table, TableBlock):
            # One table is a clean header-and-rows file a script can read.
            if not alone:
                yield [table.title]
            columns = flat_columns(table)
            yield [c.title for c in columns]
            for row in table.rows:
                yield [c.read(row, table.columns) for c in columns]
        elif isinstance(table, FiguresBlock):
            yield [table.title]
            for item in table.items:
                column = Column(title=item.label, kind=item.kind, decimals=item.decimals, blank="")
                yield [item.label, printed(item.value, column).replace("\n", ", "), item.note]
        elif isinstance(table, ProseBlock):
            if table.title:
                yield [table.title]
            for text in table.paragraphs:
                yield [text]
        else:
            yield [table.title]
        if not alone:
            yield []


def render_csv(document: ExportDocument) -> bytes:
    """The document as CSV, with the mark that makes Excel read it as UTF-8."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    for row in _csv_rows(document):
        writer.writerow([_inert(clean(v) if isinstance(v, str) else v) for v in row])
    return b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")
