"""What a screen sends when it asks for a file (ADR 0038).

Three rules live in the contract rather than in a renderer:

* A cell carries the raw value and its column says how to print it. Excel then
  gets a number it can sort and add up, and paper gets the same number printed
  the way the app prints it.
* A chart owns no numbers. It names columns of its own table, so the drawing
  cannot differ from the figures printed under it.
* Everything has a ceiling. The text is whatever the browser posted.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Final, Literal

from pydantic import Field, StrictBool, StrictFloat, StrictInt, model_validator

from src.core.schemas import StrictModel

__all__ = [
    "MEDIA_TYPES",
    "Block",
    "Cell",
    "ChartBlock",
    "ChartSeries",
    "ChartShape",
    "Column",
    "ColumnKind",
    "ExportDocument",
    "FileFormat",
    "Figure",
    "FiguresBlock",
    "HeadingBlock",
    "Link",
    "ProseBlock",
    "ProseStyle",
    "Rate",
    "ScopeItem",
    "TableBlock",
]

MAX_ROWS: Final = 20_000
MAX_COLUMNS: Final = 80
MAX_BLOCKS: Final = 400
MAX_TEXT: Final = 32_000
_HEX: Final = r"^#[0-9a-fA-F]{6}$"

Text = Annotated[str, Field(max_length=MAX_TEXT)]
# JSON from Python clients may carry NaN and Infinity; no renderer can draw them.
Finite = Annotated[float, Field(allow_inf_nan=False)]
Label = Annotated[str, Field(max_length=400)]
Colour = Annotated[str, Field(pattern=_HEX)]


class FileFormat(StrEnum):
    """The files a screen can be saved as."""

    PDF = "pdf"
    DOCX = "docx"
    XLSX = "xlsx"
    CSV = "csv"


MEDIA_TYPES: Final[dict[FileFormat, str]] = {
    FileFormat.PDF: "application/pdf",
    FileFormat.DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    FileFormat.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    FileFormat.CSV: "text/csv; charset=utf-8",
}


class ColumnKind(StrEnum):
    """How a column's values are printed, and what Excel stores."""

    TEXT = "text"
    NUMBER = "number"
    PERCENT = "percent"
    """A fraction: 0.46 prints as 46%."""
    USD = "usd"
    DATE = "date"
    DATETIME = "datetime"
    RATE = "rate"
    """A `Rate`: Excel splits it into share, count, base and range columns."""
    LINK = "link"
    LIST = "list"
    FLAG = "flag"


class Rate(StrictModel):
    """A share with the counts behind it and its stored 95% range, where known."""

    rate: Finite | None = None
    hits: int | None = None
    total: int | None = None
    low: Finite | None = None
    high: Finite | None = None


class Link(StrictModel):
    """Text that points somewhere. Only http(s) targets become live links."""

    text: Text
    url: Annotated[str, Field(max_length=4000)]


Cell = (
    StrictBool
    | StrictInt
    | Annotated[StrictFloat, Field(allow_inf_nan=False)]
    | Text
    | Rate
    | Link
    | Annotated[list[Text], Field()]
    | None
)


class Column(StrictModel):
    """One column of a table."""

    title: Label
    kind: ColumnKind = ColumnKind.TEXT
    decimals: int = Field(default=0, ge=0, le=8)
    data_only: bool = Field(
        default=False,
        description="Too wide or too detailed for a page: Excel and CSV only.",
    )
    note: Label | None = Field(
        default=None, description="What the column means, when its title cannot say it."
    )
    blank: Label = Field(default="—", description="What an unmeasured value prints as on paper.")


class TableBlock(StrictModel):
    """Rows and columns, every row the screen holds rather than the visible page."""

    type: Literal["table"] = "table"
    title: Label
    basis: Text | None = None
    note: Text | None = None
    empty: Text | None = None
    columns: list[Column] = Field(min_length=1, max_length=MAX_COLUMNS)
    rows: list[list[Cell]] = Field(max_length=MAX_ROWS)
    total_rows: int | None = Field(
        default=None, ge=0, description="How many rows exist when the screen holds only some."
    )

    @model_validator(mode="after")
    def _rectangular(self) -> TableBlock:
        """A short row would silently shift every later value one column left."""
        width = len(self.columns)
        for index, row in enumerate(self.rows):
            if len(row) != width:
                msg = f"{self.title!r} row {index} has {len(row)} cells for {width} columns."
                raise ValueError(msg)
        return self


class ChartShape(StrEnum):
    """The drawings every format can make natively."""

    BARS = "bars"
    STACKED = "stacked"
    LINE = "line"
    DONUT = "donut"


class ChartSeries(StrictModel):
    """One measured column of the chart's table."""

    column: int = Field(ge=0)
    colour: Colour | None = None


class ChartBlock(StrictModel):
    """A drawing of some columns of a table, with that table printed under it."""

    type: Literal["chart"] = "chart"
    shape: ChartShape = ChartShape.BARS
    table: TableBlock
    category: int = Field(default=0, ge=0)
    series: list[ChartSeries] = Field(min_length=1, max_length=12)
    row_colours: list[Colour | None] = Field(default_factory=list, max_length=MAX_ROWS)
    limit: int = Field(default=15, ge=1, le=60, description="Most categories a drawing holds.")

    @model_validator(mode="after")
    def _columns_exist(self) -> ChartBlock:
        """A series must name a real, numeric column of the table."""
        numeric = {ColumnKind.NUMBER, ColumnKind.PERCENT, ColumnKind.USD, ColumnKind.RATE}
        width = len(self.table.columns)
        if self.category >= width:
            msg = f"{self.table.title!r}: there is no column {self.category} to name the bars."
            raise ValueError(msg)
        for series in self.series:
            if series.column >= width or self.table.columns[series.column].kind not in numeric:
                msg = f"{self.table.title!r}: column {series.column} is not a number to draw."
                raise ValueError(msg)
        return self


class Figure(StrictModel):
    """One headline number."""

    label: Label
    value: Cell = None
    kind: ColumnKind = ColumnKind.NUMBER
    decimals: int = Field(default=0, ge=0, le=8)
    note: Text | None = None


class FiguresBlock(StrictModel):
    """A row of headline numbers."""

    type: Literal["figures"] = "figures"
    title: Label
    note: Text | None = None
    items: list[Figure] = Field(min_length=1, max_length=40)


class ProseStyle(StrEnum):
    """How running text is set."""

    BODY = "body"
    BULLETS = "bullets"
    QUOTE = "quote"


class ProseBlock(StrictModel):
    """Running text: an answer, a prescription, a list of caveats."""

    type: Literal["prose"] = "prose"
    title: Label | None = None
    style: ProseStyle = ProseStyle.BODY
    paragraphs: list[Text] = Field(max_length=2000)


class HeadingBlock(StrictModel):
    """Starts a part of the document: a tab of a screen, a group of cards."""

    type: Literal["heading"] = "heading"
    title: Label
    intro: Text | None = None


Block = Annotated[
    FiguresBlock | TableBlock | ChartBlock | ProseBlock | HeadingBlock,
    Field(discriminator="type"),
]


class ScopeItem(StrictModel):
    """One filter or setting in force when the file was made."""

    label: Label
    value: Text


class ExportDocument(StrictModel):
    """Everything one file holds, in reading order."""

    title: Label
    subtitle: Label | None = None
    project_id: Annotated[str, Field(max_length=64)] | None = Field(
        default=None, description="Whose brand dresses the file. The brand itself is never posted."
    )
    internal: bool = Field(
        default=False,
        description="Our own costs and operations: marked internal and never client-branded.",
    )
    scope: list[ScopeItem] = Field(default_factory=list, max_length=40)
    notes: list[Text] = Field(default_factory=list, max_length=60)
    blocks: list[Block] = Field(min_length=1, max_length=MAX_BLOCKS)
