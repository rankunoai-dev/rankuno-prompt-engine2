"""A table as a spreadsheet holds it: one value per column (ADR 0038).

Excel and CSV share this, so a rate splits into the same numbers in both.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Final

from src.modules.exporting.schemas import Cell, Column, ColumnKind, Link, Rate, TableBlock
from src.modules.exporting.values import clean, parse_moment

__all__ = ["FlatColumn", "flat_columns", "number_format", "raw_value"]

_LIMIT: Final = 32_000
_RATE_PARTS: Final = (
    ("rate", "", "percent"),
    ("hits", " · count", "number"),
    ("total", " · out of", "number"),
    ("low", " · 95% low", "percent"),
    ("high", " · 95% high", "percent"),
)


def number_format(kind: str, decimals: int) -> str:
    """The Excel format code for a kind of value."""
    tail = "." + "0" * decimals if decimals else ""
    return {
        "percent": f"0{tail or '.0'}%",
        "usd": "$#,##0." + "0" * (decimals or 2),
        "number": f"#,##0{tail}",
        "date": "yyyy-mm-dd",
        "datetime": 'yyyy-mm-dd hh:mm "UTC"',
    }.get(kind, "General")


def raw_value(value: Cell, column: Column) -> Any:
    """What a spreadsheet stores: a number, a real date, or plain text."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, int | float):
        return value
    if isinstance(value, Link):
        return clean(value.url)[:_LIMIT]
    if isinstance(value, list):
        return "\n".join(clean(item) for item in value)[:_LIMIT]
    if isinstance(value, str) and column.kind in {ColumnKind.DATE, ColumnKind.DATETIME}:
        moment = parse_moment(value)
        if isinstance(moment, datetime):
            return moment.replace(tzinfo=None)
        if moment is not None:
            return moment
    return clean(str(value))[:_LIMIT]


class FlatColumn:
    """One spreadsheet column, and which part of which cell fills it."""

    def __init__(self, title: str, kind: str, decimals: int, source: int, part: str) -> None:
        """Name the column and the part of the source cell it holds."""
        self.title, self.kind, self.decimals = title, kind, decimals
        self.source, self.part = source, part

    def read(self, row: list[Cell], columns: list[Column]) -> Any:
        """This column's part of its cell in `row`."""
        value = row[self.source]
        if self.part == "text":
            return (
                clean(value.text)[:_LIMIT]
                if isinstance(value, Link)
                else raw_value(value, columns[self.source])
            )
        if self.part:
            if isinstance(value, Rate):
                return getattr(value, self.part)
            return raw_value(value, columns[self.source]) if self.part == "rate" else None
        return raw_value(value, columns[self.source])


def flat_columns(table: TableBlock) -> list[FlatColumn]:
    """The table's columns with every rate split into numbers and links into text and URL.

    A part nobody measured gets no column: an empty "95% low" beside every rate
    would read as missing data.
    """
    out: list[FlatColumn] = []
    for i, column in enumerate(table.columns):
        cells = [row[i] for row in table.rows]
        if column.kind is ColumnKind.RATE:
            rates = [c for c in cells if isinstance(c, Rate)]
            for part, suffix, kind in _RATE_PARTS:
                if part == "rate" or any(getattr(r, part) is not None for r in rates):
                    title = f"{column.title}{suffix or ' · share'}"
                    out.append(FlatColumn(title, kind, 0, i, part))
        elif column.kind is ColumnKind.LINK:
            links = [c for c in cells if isinstance(c, Link)]
            if any(link.text != link.url for link in links):
                out.append(FlatColumn(column.title, "text", 0, i, "text"))
                out.append(FlatColumn(f"{column.title} · URL", "link", 0, i, ""))
            else:
                out.append(FlatColumn(column.title, "link", 0, i, ""))
        else:
            out.append(FlatColumn(column.title, column.kind.value, column.decimals, i, ""))
    return out
