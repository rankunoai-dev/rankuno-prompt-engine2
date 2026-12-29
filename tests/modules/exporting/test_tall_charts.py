"""Drawings with more rows than a page holds. A real ledger once broke the PDF."""

from __future__ import annotations

import io
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from src.core.branding import Brand
from src.modules.exporting.layout import Dress, chart_data, drawing_note, hidden_note, paper_table
from src.modules.exporting.render import render
from src.modules.exporting.schemas import ChartBlock, ChartShape, ExportDocument, FileFormat

DRESS = Dress(brand=Brand(), client="Acme", logo=None, made_at=datetime(2026, 12, 29, tzinfo=UTC))


def _chart(shape: str, series: int, rows: int, *, dated: bool = False) -> dict[str, Any]:
    first = date(2026, 9, 1)
    names = [str(first + timedelta(days=i)) if dated else f"Site {i}" for i in range(rows)]
    return {
        "type": "chart",
        "shape": shape,
        "limit": 60,
        "table": {
            "type": "table",
            "title": "Tall",
            "columns": [
                {"title": "Name", "kind": "date" if dated else "text"},
                *({"title": f"S{i}", "kind": "number"} for i in range(series)),
            ],
            # Every third row has a figure.
            "rows": [[n, *([0 if i % 3 else i + 3] * series)] for i, n in enumerate(names)],
        },
        "series": [{"column": i + 1} for i in range(series)],
    }


def _document(block: dict[str, Any]) -> ExportDocument:
    return ExportDocument.model_validate({"title": "Costs", "blocks": [block]})


@pytest.mark.parametrize("shape", ["bars", "stacked", "donut", "line"])
@pytest.mark.parametrize("series", [1, 12])
def test_the_most_a_chart_may_hold_still_makes_a_pdf(shape: str, series: int) -> None:
    block = _chart(shape, series if shape != "donut" else 1, 60)
    pdf = PdfReader(io.BytesIO(render(_document(block), FileFormat.PDF, DRESS)))
    text = " ".join(page.extract_text() for page in pdf.pages)
    assert "Site 59" in text  # the table still has every row


def test_bars_cut_to_a_page_say_so() -> None:
    pdf = PdfReader(io.BytesIO(render(_document(_chart("bars", 1, 60)), FileFormat.PDF, DRESS)))
    assert "The drawing shows the first" in " ".join(p.extract_text() for p in pdf.pages)


def test_days_with_nothing_are_not_drawn_and_the_newest_stay() -> None:
    data = chart_data(ChartBlock.model_validate(_chart("stacked", 1, 300, dated=True)))
    assert data is not None
    assert len(data.categories) == 60
    assert all(data.plots[0].values)
    assert data.categories[-1] == "25 Jun 2027"
    assert drawing_note(data) == "The drawing shows the newest 60 days that have a figure."


def test_a_spreadsheet_chart_reads_every_day() -> None:
    made = render(_document(_chart("stacked", 2, 100, dated=True)), FileFormat.XLSX, DRESS)
    drawn = load_workbook(io.BytesIO(made))["Tall"]._charts[0]
    assert drawn.barDir == "col"
    cells = drawn.series[0].val.numRef.f.replace("$", "").split(":")
    assert (
        int(cells[1].lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")) - int(cells[0].split("!")[1][1:]) == 99
    )


def test_quiet_days_are_counted_not_printed_but_unmeasured_days_stay() -> None:
    block = _chart("stacked", 1, 9, dated=True)["table"]
    block["rows"][1][1] = None
    text = " ".join(
        page.extract_text()
        for page in PdfReader(io.BytesIO(render(_document(block), FileFormat.PDF, DRESS))).pages
    )
    assert "5 days with nothing but zeros not printed." in text.replace("\n", " ")
    assert "2 Sep 2026" in text
    assert "3 Sep 2026" not in text
    book = load_workbook(io.BytesIO(render(_document(block), FileFormat.XLSX, DRESS)))
    assert (
        sum(isinstance(row[0], datetime) for row in book["Tall"].iter_rows(values_only=True)) == 9
    )


@pytest.mark.parametrize(
    ("rows", "limit", "total", "shape"),
    [
        (6, 15, None, ChartShape.DONUT),
        (20, 15, None, ChartShape.BARS),
        (6, 15, 40, ChartShape.BARS),
    ],
)
def test_a_ring_is_drawn_only_when_it_holds_every_part(
    rows: int, limit: int, total: int | None, shape: ChartShape
) -> None:
    block = _chart("donut", 1, rows) | {"limit": limit}
    block["table"]["total_rows"] = total
    data = chart_data(ChartBlock.model_validate(block))
    assert data is not None
    assert data.shape is shape
    text = "".join(
        page.extract_text()
        for page in PdfReader(io.BytesIO(render(_document(block), FileFormat.PDF, DRESS))).pages
    )
    # Bars print the figure and no share, so nothing disagrees with the table.
    assert ("%" in text) is (shape is ChartShape.DONUT)


def test_the_note_does_not_promise_rows_the_screen_never_sent() -> None:
    block = _chart("bars", 1, 6)
    table = ChartBlock.model_validate(block).table.model_copy(update={"total_rows": 40})
    table.columns[1].data_only = True
    note = hidden_note(table, paper_table(table))
    assert "6 of 40 rows" in note
    assert "hold those 6 rows and every column" in note


def test_parts_that_cancel_out_still_make_a_pdf() -> None:
    block = _chart("donut", 1, 2)
    block["table"]["rows"] = [["Up", 5], ["Down", -5]]
    data = chart_data(ChartBlock.model_validate(block))
    assert data is not None
    assert data.shape is ChartShape.BARS
    assert render(_document(block), FileFormat.PDF, DRESS).startswith(b"%PDF")


def test_every_heading_is_a_bookmark_and_every_page_has_the_footer() -> None:
    blocks = [
        block
        for i in range(3)
        for block in ({"type": "heading", "title": f"Part {i}"}, _chart("bars", 1, 60))
    ]
    document = ExportDocument.model_validate({"title": "Costs", "blocks": blocks})
    pdf = PdfReader(io.BytesIO(render(document, FileFormat.PDF, DRESS)))
    titles = [entry.title for entry in pdf.outline if not isinstance(entry, list)]
    assert [t for t in titles if t.startswith("Part")] == ["Part 0", "Part 1", "Part 2"]
    assert titles.count("Tall") == 3
    for number, page in enumerate(pdf.pages, start=1):
        assert f"Page {number}" in page.extract_text()
