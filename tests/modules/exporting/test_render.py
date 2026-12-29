"""The four files say the same thing, and outside text stays text (ADR 0038)."""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import UTC, datetime
from typing import Any

import pytest
from docx import Document
from openpyxl import load_workbook
from pydantic import ValidationError
from pypdf import PdfReader

from src.core.branding import Brand
from src.modules.exporting.layout import PAPER_ROWS, Dress, chart_data, is_landscape
from src.modules.exporting.render import file_name, render
from src.modules.exporting.schemas import (
    Cell,
    ChartBlock,
    Column,
    ColumnKind,
    ExportDocument,
    FileFormat,
    Rate,
    TableBlock,
)
from src.modules.exporting.values import latin, printed, safe_url

NOW = datetime(2026, 12, 29, 6, 30, tzinfo=UTC)
DRESS = Dress(
    brand=Brand(agency_name="RankUno", primary_colour="#0b5d7a"),
    client="Acme",
    logo=None,
    made_at=NOW,
)
RATE = {"rate": 137 / 300, "hits": 137, "total": 300, "low": 0.4, "high": 0.51}


def table(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "type": "table",
        "title": "Prompts",
        "basis": "300 answers over 1 run",
        "note": "A caveat that travels.",
        "columns": [
            {"title": "Prompt", "note": "As it was asked"},
            {"title": "Named", "kind": "rate"},
            {"title": "Searches", "kind": "number"},
            {"title": "Seen", "kind": "date"},
            {"title": "Page", "kind": "link"},
            {"title": "Prompt id", "data_only": True},
        ],
        "rows": [
            [
                "=1+1 best tool",
                RATE,
                1200,
                "2026-09-01",
                {"text": "acme.com/a", "url": "https://acme.com/a?b=1&c=2"},
                "p-1",
            ],
            ["second <b>", None, None, None, None, "p-2"],
        ],
    }
    return base | over


def document(*blocks: dict[str, Any], **over: Any) -> ExportDocument:
    base = {
        "title": "Visibility",
        "scope": [{"label": "Period", "value": "Latest"}],
        "notes": ["Three pairs gave no answer."],
        "blocks": list(blocks) or [table()],
    }
    return ExportDocument.model_validate(base | over)


def pdf_text(doc: ExportDocument) -> str:
    reader = PdfReader(io.BytesIO(render(doc, FileFormat.PDF, DRESS)))
    return "\n".join(page.extract_text() for page in reader.pages)


def word_text(data: bytes) -> str:
    doc = Document(io.BytesIO(data))
    cells = [c.text for t in doc.tables for r in t.rows for c in r.cells]
    return "\n".join([*(p.text for p in doc.paragraphs), *cells])


def book(doc: ExportDocument) -> Any:
    return load_workbook(io.BytesIO(render(doc, FileFormat.XLSX, DRESS)))


def csv_rows(doc: ExportDocument) -> list[list[str]]:
    text = render(doc, FileFormat.CSV, DRESS).decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text)))


class TestSameFacts:
    def test_paper_files_carry_scope_notes_rate_and_caveat(self) -> None:
        doc = document()
        for text in (pdf_text(doc), word_text(render(doc, FileFormat.DOCX, DRESS))):
            for expected in (
                "Acme",
                "Latest",
                "Three pairs gave no answer.",
                "46% (137 of 300)",
                "95% range 40–51%",
                "1,200",
                "1 Sep 2026",
                "A caveat that travels.",
                "Prompt: As it was asked.",
            ):
                assert expected in text

    def test_a_column_kept_off_the_page_is_named_there_and_present_in_excel(self) -> None:
        doc = document()
        text = pdf_text(doc)
        assert "p-1" not in text
        assert "They add: Prompt id." in text.replace("\n", " ")
        assert "p-1" in [c.value for row in book(doc)["Prompts"].rows for c in row]

    def test_excel_splits_a_rate_into_real_numbers(self) -> None:
        sheet = book(document())["Prompts"]
        rows = [[c.value for c in row] for row in sheet.iter_rows(min_row=5)]
        assert rows[0][1:6] == [
            "Named · share",
            "Named · count",
            "Named · out of",
            "Named · 95% low",
            "Named · 95% high",
        ]
        assert rows[1][1:6] == pytest.approx([137 / 300, 137, 300, 0.4, 0.51])
        assert rows[1][6] == 1200
        assert rows[1][7] == datetime(2026, 9, 1)  # noqa: DTZ001 - Excel has no time zones

    def test_an_unmeasured_value_is_blank_in_excel_never_zero(self) -> None:
        sheet = book(document())["Prompts"]
        last = [c.value for c in list(sheet.rows)[-1]]
        assert last[1:8] == [None] * 7

    def test_column_note_becomes_a_header_comment(self) -> None:
        sheet = book(document())["Prompts"]
        assert sheet["A5"].comment.text == "As it was asked"

    def test_csv_of_one_table_is_only_header_and_rows(self) -> None:
        rows = csv_rows(document())
        assert rows[0][0] == "Prompt"
        assert len(rows) == 3

    def test_csv_of_several_blocks_names_each(self) -> None:
        rows = csv_rows(
            document(
                {"type": "heading", "title": "Part one"},
                {"type": "figures", "title": "Key", "items": [{"label": "Named", "value": 4}]},
                {"type": "prose", "title": "Answer", "paragraphs": ["Hello"]},
                table(),
            )
        )
        firsts = [r[0] for r in rows if r]
        assert firsts[:5] == ["Part one", "Key", "Named", "Answer", "Hello"]
        assert "Prompts" in firsts


class TestUntrustedText:
    def test_excel_keeps_a_leading_equals_as_text(self) -> None:
        cell = book(document())["Prompts"]["A6"]
        assert cell.value == "=1+1 best tool"
        assert cell.data_type == "s"

    @pytest.mark.parametrize("bad", ["=1+1", "+1", "-1", "@x", " =1", "\t=1"])
    def test_csv_disarms_formulas(self, bad: str) -> None:
        rows = csv_rows(document(table(columns=[{"title": "A"}], rows=[[bad]])))
        assert rows[1][0].startswith("'")

    def test_csv_leaves_negative_numbers_alone(self) -> None:
        doc = document(table(columns=[{"title": "A", "kind": "number"}], rows=[[-3]]))
        assert csv_rows(doc)[1] == ["-3"]

    @pytest.mark.parametrize("url", ["javascript:alert(1)", "file:///c:/x", "x", "http://[", ""])
    def test_only_web_links_are_live(self, url: str) -> None:
        assert safe_url(url) is None

    def test_a_script_link_never_reaches_a_file(self) -> None:
        cell = {"text": "click", "url": "javascript:alert(1)"}
        doc = document(table(columns=[{"title": "A", "kind": "link"}], rows=[[cell]]))
        with zipfile.ZipFile(io.BytesIO(render(doc, FileFormat.DOCX, DRESS))) as word:
            assert b"javascript" not in word.read("word/_rels/document.xml.rels")
        assert b"javascript" not in render(doc, FileFormat.PDF, DRESS)
        assert book(doc)["Prompts"]["B6"].hyperlink is None

    def test_control_characters_do_not_break_the_office_files(self) -> None:
        doc = document(table(title="Bad\x07 [name]*?", columns=[{"title": "A"}], rows=[["x\x00y"]]))
        assert "xy" in word_text(render(doc, FileFormat.DOCX, DRESS))
        assert len(book(doc).sheetnames) == 2

    def test_markup_is_printed_not_obeyed(self) -> None:
        assert "second <b>" in pdf_text(document())

    def test_pdf_text_falls_back_to_letters_it_can_draw(self) -> None:
        assert latin("Šiauliai → ≥ 3 ő") == "Šiauliai -> >= 3 o"
        assert latin("東京") == "??"


class TestSize:
    def test_paper_stops_and_says_so_while_excel_has_everything(self) -> None:
        many = PAPER_ROWS + 25
        doc = document(
            table(
                columns=[{"title": "A"}],
                rows=[[f"row {i}"] for i in range(many)],
                total_rows=900,
            )
        )
        text = pdf_text(doc).replace("\n", " ")
        assert f"This holds {many} of 900 rows." in text
        assert f"The first {PAPER_ROWS} of {many} rows are printed." in text
        assert f"row {many - 1}" not in text
        assert book(doc)["Prompts"].max_row >= many

    def test_a_very_long_answer_renders(self) -> None:
        long = "word " * 3400
        doc = document(
            table(columns=[{"title": "A"}, {"title": "B"}], rows=[[long, "x"]]),
            {"type": "prose", "paragraphs": [long]},
        )
        assert "the Excel file has the full text" in pdf_text(doc).replace("\n", " ")
        assert len(book(doc)["Prompts"]["A6"].value) > 16_000

    def test_a_wide_table_turns_the_page(self) -> None:
        assert not is_landscape(document(table(columns=[{"title": "A"}], rows=[["x"]])))
        wide = table(columns=[{"title": f"Column {i}"} for i in range(12)], rows=[["value"] * 12])
        assert is_landscape(document(wide))

    def test_an_empty_table_explains_itself(self) -> None:
        doc = document(table(rows=[], empty="Nothing moved."))
        assert "Nothing moved." in pdf_text(doc)
        assert "Nothing moved." in word_text(render(doc, FileFormat.DOCX, DRESS))
        assert "Nothing moved." in [c.value for r in book(doc)["Prompts"].rows for c in r]


def chart(shape: str, rows: list[list[Any]], **over: Any) -> dict[str, Any]:
    columns = [{"title": "Platform"}, {"title": "Linked", "kind": "percent"}]
    held = table(title="By platform", columns=columns, rows=rows)
    return {"type": "chart", "shape": shape, "table": held, "series": [{"column": 1}]} | over


class TestCharts:
    ROWS = [["ChatGPT", 0.4], ["Perplexity", None], ["Other", 0.2]]

    @pytest.mark.parametrize("shape", ["bars", "stacked", "line", "donut"])
    def test_every_shape_draws_in_every_format(self, shape: str) -> None:
        doc = document(chart(shape, self.ROWS))
        assert render(doc, FileFormat.PDF, DRESS).startswith(b"%PDF")
        with zipfile.ZipFile(io.BytesIO(render(doc, FileFormat.DOCX, DRESS))) as word:
            xml = word.read("word/charts/chart1.xml").decode()
        # Two readings, and nothing at all where nobody measured.
        assert "<c:v>0.4</c:v>" in xml
        assert xml.count('<c:pt idx="1"><c:v>Perplexity') == 1
        assert '<c:pt idx="1"><c:v>0' not in xml
        assert len(book(doc)["By platform"]._charts) == 1

    def test_a_platform_keeps_its_own_colour(self) -> None:
        block = ChartBlock.model_validate(chart("bars", self.ROWS))
        data = chart_data(block)
        assert data is not None
        assert data.row_colours[:2] == ["#EB6834", "#1BAF7A"]

    def test_a_line_keeps_the_newest_points(self) -> None:
        rows = [[f"2026-01-{i + 1:02d}", 0.1] for i in range(28)] * 2
        data = chart_data(ChartBlock.model_validate(chart("line", rows)))
        assert data is not None
        assert data.left_out == 16
        assert data.categories[-1] == "2026-01-28"

    def test_nothing_to_draw_leaves_only_the_table(self) -> None:
        doc = document(chart("bars", [["ChatGPT", None]]))
        with zipfile.ZipFile(io.BytesIO(render(doc, FileFormat.DOCX, DRESS))) as word:
            assert "word/charts/chart1.xml" not in word.namelist()
        assert "By platform" in pdf_text(doc)

    def test_too_many_donut_parts_become_bars_in_excel(self) -> None:
        doc = document(chart("donut", [[f"Part {i}", 0.1] for i in range(9)]))
        assert type(book(doc)["By platform"]._charts[0]).__name__ == "BarChart"

    def test_counts_and_money_draw(self) -> None:
        for kind in ("number", "usd"):
            held = table(
                title="T",
                columns=[
                    {"title": "V"},
                    {"title": "A", "kind": kind},
                    {"title": "B", "kind": kind},
                ],
                rows=[["openai", 220, 4], ["perplexity", 180, 30]],
            )
            for shape in ("stacked", "bars"):
                doc = document(
                    {
                        "type": "chart",
                        "shape": shape,
                        "table": held,
                        "series": [{"column": 1}, {"column": 2, "colour": "#B3261E"}],
                    }
                )
                for fmt in (FileFormat.PDF, FileFormat.DOCX, FileFormat.XLSX):
                    assert len(render(doc, fmt, DRESS)) > 1000


class TestContract:
    def test_a_short_row_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="cells for 6 columns"):
            document(table(rows=[["only one"]]))

    @pytest.mark.parametrize("over", [{"series": [{"column": 0}]}, {"category": 9}])
    def test_a_chart_must_name_real_numeric_columns(self, over: dict[str, Any]) -> None:
        with pytest.raises(ValidationError):
            document(chart("bars", self_rows(), **over))

    @pytest.mark.parametrize(
        ("value", "kind", "expected"),
        [
            (0.125, "percent", "13%"),
            (1.5, "usd", "$1.50"),
            (-2, "usd", "-$2.00"),
            (True, "flag", "Yes"),
            (["a", "b"], "list", "a, b"),
            ("2026-09-01T10:00:00+05:30", "datetime", "1 Sep 2026, 04:30 UTC"),
            ("soon", "date", "soon"),
            (None, "number", "—"),
            (Rate(hits=3, total=4), "rate", "3 of 4"),
            (Rate(hits=3, rate=0.5), "rate", "3 (50%)"),
            (Rate(rate=0.5), "rate", "50%"),
            (Rate(rate=0.5, total=8), "rate", "50% (of 8)"),
            (Rate(), "rate", "—"),
        ],
    )
    def test_printing(self, value: Cell, kind: str, expected: str) -> None:
        assert printed(value, Column(title="x", kind=ColumnKind(kind))) == expected

    def test_file_name_is_plain_and_dated(self) -> None:
        doc = document(title='Où: "là" / ../x\r\n')
        assert file_name(doc, FileFormat.DOCX, DRESS) == "acme-ou-la-x-2026-12-29.docx"

    def test_table_model_defaults(self) -> None:
        assert TableBlock(title="t", columns=[Column(title="a")], rows=[]).total_rows is None


def self_rows() -> list[list[Any]]:
    return TestCharts.ROWS


def test_logo_internal_mark_and_every_block_render() -> None:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (200, 60), "red").save(buffer, "PNG")
    dress = Dress(brand=DRESS.brand, client=None, logo=buffer.getvalue(), made_at=NOW)
    doc = document(
        {"type": "heading", "title": "Part", "intro": "Why"},
        {
            "type": "figures",
            "title": "Key",
            "note": "n",
            "items": [{"label": "Rate", "kind": "rate", "value": RATE}, {"label": "None"}],
        },
        {"type": "prose", "style": "bullets", "title": "List", "paragraphs": ["one", ""]},
        {"type": "prose", "style": "quote", "paragraphs": ["said"]},
        internal=True,
        subtitle="Costs",
    )
    for fmt in (FileFormat.PDF, FileFormat.DOCX, FileFormat.XLSX):
        data = render(doc, fmt, dress)
        assert len(data) > 1000
    assert "INTERNAL, NOT FOR CLIENTS" in word_text(render(doc, FileFormat.DOCX, dress))
    assert "Not measured" in pdf_text(doc)
