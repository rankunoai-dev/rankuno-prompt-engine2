"""Page decisions the PDF and the Word file share (ADR 0038).

Both read the same rules, so a table that turns the page sideways in one turns
it sideways in the other, and both leave out the same columns and rows.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from reportlab.pdfbase.pdfmetrics import stringWidth

from src.core.branding import Brand
from src.core.platform_style import ENGINE_COLOR, NEUTRAL
from src.modules.exporting.schemas import (
    Block,
    Cell,
    ChartBlock,
    ChartShape,
    Column,
    ColumnKind,
    ExportDocument,
    TableBlock,
)
from src.modules.exporting.values import clip, latin, number_of, printed

__all__ = [
    "LANDSCAPE",
    "PAPER_ROWS",
    "PORTRAIT",
    "ChartData",
    "Dress",
    "PaperTable",
    "Plot",
    "chart_data",
    "column_notes",
    "column_widths",
    "drawing_note",
    "hidden_note",
    "is_dated",
    "is_landscape",
    "paper_table",
    "tables_of",
]

PORTRAIT: Final = 494.0
"""Usable width of an A4 page in points, inside 18 mm margins."""
LANDSCAPE: Final = 740.0
PAPER_ROWS: Final = 400
"""A page table past this is not read. The file says so and names Excel."""
_PAD: Final = 12.0
_STRETCH: Final = 48.0
_SAMPLE: Final = 120
_NUMERIC: Final = frozenset({"number", "percent", "usd", "rate"})
_SERIES: Final = ("#2A78D6", "#EB6834", "#1BAF7A", "#D99A00", "#D95F9A", "#7C6CE0")


@dataclass(frozen=True)
class Dress:
    """How the file is presented: whose name, whose colour, when it was made."""

    brand: Brand
    client: str | None
    logo: bytes | None
    made_at: datetime


@dataclass(frozen=True)
class PaperTable:
    """A table cut down to what a page carries."""

    columns: list[Column]
    rows: list[list[Cell]]
    hidden_columns: list[str]
    hidden_rows: int
    quiet_days: int = 0


@dataclass(frozen=True)
class Plot:
    """One drawn series: `None` is a gap."""

    name: str
    colour: str
    values: list[float | None]


@dataclass(frozen=True)
class ChartData:
    """What a drawing needs, already cut to the categories it can hold."""

    shape: ChartShape
    categories: list[str]
    plots: list[Plot]
    row_colours: list[str]
    unit: str
    decimals: int
    left_out: int
    dated: bool = False


def drawing_note(data: ChartData) -> str:
    """What the drawing leaves out of the table under it, or nothing."""
    if not data.left_out:
        return ""
    count = len(data.categories)
    if data.dated and data.shape is not ChartShape.LINE:
        return f"The drawing shows the newest {count} days that have a figure."
    which = "newest" if data.shape is ChartShape.LINE else "first"
    return f"The drawing shows the {which} {count} rows of the table."


def _is_quiet_day(row: list[Cell], table: TableBlock) -> bool:
    """Whether the row is a date with nothing but zeros after it.

    A zero is a reading, so the page says how many such days it left out. A day
    nobody measured is not quiet: its blanks stay on the page.
    """
    return (
        len(row) > 1
        and table.columns[0].kind is ColumnKind.DATE
        and all(isinstance(v, int | float) and not isinstance(v, bool) and v == 0 for v in row[1:])
    )


def paper_table(table: TableBlock) -> PaperTable:
    """The columns and rows a page prints."""
    keep = [i for i, column in enumerate(table.columns) if not column.data_only]
    if not keep:
        keep = [0]
    loud = [row for row in table.rows if not _is_quiet_day(row, table)]
    rows = [[row[i] for i in keep] for row in loud[:PAPER_ROWS]]
    return PaperTable(
        columns=[table.columns[i] for i in keep],
        rows=rows,
        hidden_columns=[c.title for i, c in enumerate(table.columns) if i not in keep],
        hidden_rows=max(0, len(loud) - PAPER_ROWS),
        quiet_days=len(table.rows) - len(loud),
    )


def column_notes(paper: PaperTable) -> str:
    """What the printed columns mean, for those whose title cannot say it."""
    return " ".join(f"{c.title}: {c.note.rstrip('.')}." for c in paper.columns if c.note)


def hidden_note(table: TableBlock, paper: PaperTable) -> str:
    """What the page leaves out, so nothing is missing without saying so."""
    parts: list[str] = []
    if table.total_rows is not None and table.total_rows > len(table.rows):
        parts.append(f"This holds {len(table.rows):,} of {table.total_rows:,} rows.")
    if paper.quiet_days:
        days = "1 day" if paper.quiet_days == 1 else f"{paper.quiet_days:,} days"
        parts.append(f"{days} with nothing but zeros not printed.")
    if paper.hidden_rows:
        parts.append(
            f"The first {PAPER_ROWS:,} of {len(paper.rows) + paper.hidden_rows:,} rows are printed."
        )
    if paper.hidden_rows or paper.hidden_columns or paper.quiet_days:
        extra = f" They add: {', '.join(paper.hidden_columns)}." if paper.hidden_columns else ""
        partial = table.total_rows is not None and table.total_rows > len(table.rows)
        held = (
            f"those {len(table.rows):,} rows and every column"
            if partial
            else "every row and column"
        )
        parts.append(f"The Excel and CSV files hold {held}.{extra}")
    return " ".join(parts)


def tables_of(blocks: Sequence[Block]) -> Iterator[TableBlock]:
    """Every table in the document, a chart's own table included."""
    for block in blocks:
        if isinstance(block, TableBlock):
            yield block
        elif isinstance(block, ChartBlock):
            yield block.table


def _demand(paper: PaperTable, size: float) -> tuple[list[float], list[float]]:
    """The narrowest and the most comfortable width of each column."""
    least: list[float] = []
    ideal: list[float] = []
    for index, column in enumerate(paper.columns):
        head = latin(column.title)
        texts = [latin(clip(printed(r[index], column), 200)) for r in paper.rows[:_SAMPLE]]
        words = [w for t in (head, *texts) for w in t.split()] or [""]
        cap = 90.0 if column.kind.value not in _NUMERIC else 130.0
        word = max(stringWidth(w, "Helvetica-Bold", size) for w in words)
        lines = [line for t in (head, *texts) for line in t.split("\n")]
        line = max(stringWidth(t, "Helvetica-Bold", size) for t in lines)
        least.append(min(word, cap) + _PAD)
        ideal.append(max(min(line, 260.0), min(word, cap)) + _PAD)
    return least, ideal


def column_widths(paper: PaperTable, width: float, size: float = 8.0) -> list[float]:
    """Column widths that fit `width` and give the room to the text that needs it."""
    least, ideal = _demand(paper, size)
    if sum(ideal) <= width:
        # Filling the page would push a two-column table's number far from its name.
        spare = min((width - sum(ideal)) / len(ideal), _STRETCH)
        return [w + spare for w in ideal]
    if sum(least) >= width:
        return [w * width / sum(least) for w in least]
    want = [i - m for i, m in zip(ideal, least, strict=True)]
    spare = width - sum(least)
    return [m + spare * w / sum(want) for m, w in zip(least, want, strict=True)]


def is_landscape(document: ExportDocument) -> bool:
    """Whether any table is too wide to read on an upright page."""
    for table in tables_of(document.blocks):
        paper = paper_table(table)
        least, ideal = _demand(paper, 8.0)
        if sum(least) > PORTRAIT or sum(min(w, 140.0) for w in ideal) > PORTRAIT * 1.15:
            return True
    return False


def _named_colour(name: str) -> str | None:
    """A platform's own colour when the text names one."""
    key = name.upper().replace(" ", "_")
    short = {
        "AI_OVERVIEW": "GOOGLE_AI_OVERVIEW",
        "CHATGPT": "CHATGPT_SEARCH",
        "AI_MODE": "GOOGLE_AI_MODE",
    }
    key = short.get(key, key)
    return f"#{ENGINE_COLOR[key]}" if key in ENGINE_COLOR else None


def is_dated(block: ChartBlock) -> bool:
    """Whether each bar or point stands for a day."""
    kind = block.table.columns[block.category].kind
    return kind in {ColumnKind.DATE, ColumnKind.DATETIME}


def chart_data(block: ChartBlock, *, paper: bool = True) -> ChartData | None:
    """The numbers to draw, or `None` when there is nothing to see.

    Anything over time keeps its newest points; everything else keeps its first
    rows, which is the order the screen ranked them in. Bars per day drop the days
    with nothing on them on `paper`; a spreadsheet's chart reads a run of cells, so
    it draws them all.

    A ring whose parts are not all here becomes bars: its shares would be shares
    of the parts drawn, not of the whole. So does one with a value below zero.
    """
    table = block.table
    rows = table.rows
    line = block.shape is ChartShape.LINE
    limit = max(block.limit, 40) if line else block.limit
    dated = is_dated(block)
    picked = list(range(len(rows)))
    if dated and not line and not paper:
        limit = len(rows)
    elif dated and not line:
        picked = [i for i in picked if any(number_of(rows[i][s.column]) for s in block.series)]
    shape = block.shape
    partial = table.total_rows is not None and table.total_rows > len(rows)
    if shape is ChartShape.DONUT:
        below = any((number_of(row[block.series[0].column]) or 0) < 0 for row in rows)
        if partial or below or len(picked) > limit:
            shape = ChartShape.BARS
    picked = picked[-limit:] if line or dated else picked[:limit]
    shown = [rows[i] for i in picked]
    plots = [
        Plot(
            name=table.columns[s.column].title,
            colour=s.colour
            or _named_colour(table.columns[s.column].title)
            or _SERIES[i % len(_SERIES)],
            values=[number_of(row[s.column]) for row in shown],
        )
        for i, s in enumerate(block.series)
    ]
    if not any(v for plot in plots for v in plot.values):
        return None
    if line and len(shown) < 2:  # noqa: PLR2004 - one point is not a trend
        return None
    names = [printed(row[block.category], table.columns[block.category]) for row in shown]
    given = [block.row_colours[i] if i < len(block.row_colours) else None for i in picked]
    single = shape is ChartShape.DONUT
    colours = [
        given[i]
        or _named_colour(name)
        or (_SERIES[i % len(_SERIES)] if single and i < len(_SERIES) else None)
        or (f"#{NEUTRAL}" if single else plots[0].colour)
        for i, name in enumerate(names)
    ]
    first = table.columns[block.series[0].column]
    unit = "percent" if first.kind.value in {"percent", "rate"} else first.kind.value
    return ChartData(
        shape=shape,
        categories=names,
        plots=plots,
        row_colours=colours,
        unit=unit,
        decimals=first.decimals,
        left_out=len(rows) - len(shown),
        dated=dated,
    )
