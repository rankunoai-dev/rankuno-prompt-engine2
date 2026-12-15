"""Reading a client's prompt list out of the file they actually sent.

Every fixture here is a real file: the spreadsheets are written by openpyxl and
the Word documents are assembled as the ZIP of XML that a `.docx` is. A test
that fed the parser a hand-made dict would pass while the parser failed on
anything Word produced.
"""

from __future__ import annotations

import io
import zipfile

import pytest
from openpyxl import Workbook

from src.modules.control_plane.prompt_files import (
    MAX_UPLOAD_BYTES,
    UnsupportedUpload,
    extract_prompts,
)

WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def make_xlsx(rows: list[list[object]]) -> bytes:
    """A one-sheet workbook with these rows."""
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def make_docx(paragraphs: list[str], table: list[list[str]] | None = None) -> bytes:
    """A minimal but genuine .docx: the ZIP, the content types, the body."""
    body = "".join(f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>" for text in paragraphs)
    if table:
        cells = "".join(
            "<w:tr>"
            + "".join(f"<w:tc><w:p><w:r><w:t>{cell}</w:t></w:r></w:p></w:tc>" for cell in row)
            + "</w:tr>"
            for row in table
        )
        body += f"<w:tbl>{cells}</w:tbl>"
    document = (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<w:document xmlns:w="{WORD_NS}"><w:body>{body}</w:body></w:document>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
            'package/2006/content-types"><Default Extension="xml" '
            'ContentType="application/xml"/></Types>',
        )
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()


# -- spreadsheets ---------------------------------------------------------


def test_xlsx_with_headers_maps_the_named_columns() -> None:
    data = make_xlsx(
        [
            ["Prompt ID", "Prompt", "Core keyword", "Section"],
            ["p-001", "best term life insurance in canada", "term life", "Life"],
            ["p-002", "how does critical illness cover work", "critical illness", "Health"],
        ]
    )
    assert extract_prompts("list.xlsx", data).splitlines() == [
        "best term life insurance in canada | term life | Life",
        "how does critical illness cover work | critical illness | Health",
    ]


def test_prompt_id_column_is_not_mistaken_for_the_prompt() -> None:
    """'Prompt ID' matches no header in the list, so the real column wins."""
    data = make_xlsx([["Prompt ID", "Question"], ["p-001", "what is whole life cover"]])
    assert extract_prompts("list.xlsx", data) == "what is whole life cover"


def test_xlsx_without_headers_keeps_its_first_row() -> None:
    """An unheaded list's opening line is a prompt, not a header to discard."""
    data = make_xlsx([["best travel insurance hong kong"], ["cheapest vhis plan"]])
    assert extract_prompts("list.xlsx", data).splitlines() == [
        "best travel insurance hong kong",
        "cheapest vhis plan",
    ]


def test_a_pipe_inside_a_cell_does_not_split_the_prompt() -> None:
    data = make_xlsx([["Prompt"], ["term life | whole life: which is better"]])
    line = extract_prompts("list.xlsx", data)
    assert line == "term life / whole life: which is better"
    assert line.count("|") == 0


def test_newlines_inside_a_cell_become_one_line() -> None:
    data = make_xlsx([["Prompt"], ["what is\nterm life\ninsurance"]])
    assert extract_prompts("list.xlsx", data) == "what is term life insurance"


def test_empty_rows_are_dropped() -> None:
    data = make_xlsx([["Prompt"], ["a real prompt here"], [None], [""], ["another real prompt"]])
    assert extract_prompts("list.xlsx", data).splitlines() == [
        "a real prompt here",
        "another real prompt",
    ]


# -- word -----------------------------------------------------------------


def test_docx_paragraphs_become_prompts() -> None:
    data = make_docx(["best term life insurance", "", "how much cover do i need"])
    assert extract_prompts("brief.docx", data).splitlines() == [
        "best term life insurance",
        "how much cover do i need",
    ]


def test_docx_table_rows_carry_keyword_and_section() -> None:
    data = make_docx(
        [],
        table=[
            ["Prompt", "Keyword", "Topic"],
            ["best savings plan in hong kong", "savings plan", "Wealth"],
        ],
    )
    assert extract_prompts("brief.docx", data) == (
        "best savings plan in hong kong | savings plan | Wealth"
    )


def test_a_table_paragraph_is_not_also_read_as_its_own_prompt() -> None:
    """Word nests a paragraph inside every cell; reading both would double it."""
    data = make_docx(["a heading paragraph prompt"], table=[["a cell prompt", "kw", "topic"]])
    lines = extract_prompts("brief.docx", data).splitlines()
    assert lines == ["a heading paragraph prompt", "a cell prompt | kw | topic"]


# -- text -----------------------------------------------------------------


def test_csv_is_read_with_its_headers() -> None:
    data = b"Prompt,Keyword,Section\nbest income protection,income protection,Protection\n"
    assert extract_prompts("list.csv", data) == (
        "best income protection | income protection | Protection"
    )


def test_tsv_is_read_with_tabs() -> None:
    data = b"Prompt\tKeyword\nbest annuity rates\tannuity\n"
    assert extract_prompts("list.tsv", data) == "best annuity rates | annuity"


def test_a_bom_does_not_become_part_of_the_first_prompt() -> None:
    data = "﻿Prompt\nbest term life cover\n".encode()
    assert extract_prompts("list.csv", data) == "best term life cover"


def test_pipe_delimited_text_passes_through_unchanged() -> None:
    data = b"best term life | term life | Life\nwhole life cost | whole life | Life\n"
    assert extract_prompts("prompts.txt", data).splitlines() == [
        "best term life | term life | Life",
        "whole life cost | whole life | Life",
    ]


# -- refusals -------------------------------------------------------------


def test_old_binary_xls_is_named_not_mis_parsed() -> None:
    """An .xls is an OLE2 container, not a ZIP: say so, with what to do."""
    data = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 512
    with pytest.raises(UnsupportedUpload, match="Save As"):
        extract_prompts("legacy.xls", data)


def test_an_xls_renamed_to_xlsx_is_still_recognised() -> None:
    """The bytes decide, not the extension an analyst typed."""
    data = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 512
    with pytest.raises(UnsupportedUpload, match="binary Excel"):
        extract_prompts("legacy.xlsx", data)


def test_an_unsupported_extension_lists_what_is_supported() -> None:
    with pytest.raises(UnsupportedUpload, match=r"\.xlsx, \.docx, \.csv"):
        extract_prompts("list.pdf", b"%PDF-1.4 something")


def test_an_empty_file_is_refused() -> None:
    with pytest.raises(UnsupportedUpload, match="empty"):
        extract_prompts("list.xlsx", b"")


def test_an_oversized_file_is_refused_before_it_is_parsed() -> None:
    with pytest.raises(UnsupportedUpload, match="under 8 MB"):
        extract_prompts("list.xlsx", b"x" * (MAX_UPLOAD_BYTES + 1))


def test_a_zip_bomb_is_refused_from_its_directory_not_its_contents() -> None:
    """A small archive declaring gigabytes is refused before any decompression."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"\0" * (200 * 1024 * 1024))
    bomb = buffer.getvalue()
    assert len(bomb) < MAX_UPLOAD_BYTES
    with pytest.raises(UnsupportedUpload, match="was not read"):
        extract_prompts("bomb.docx", bomb)


def test_a_file_with_no_readable_prompts_says_where_to_put_them() -> None:
    with pytest.raises(UnsupportedUpload, match="one prompt per row"):
        extract_prompts("list.xlsx", make_xlsx([["Prompt"], ["ab"]]))


def test_a_corrupt_office_file_is_refused_with_advice() -> None:
    with pytest.raises(UnsupportedUpload, match="Re-save"):
        extract_prompts("list.docx", b"not a zip at all, just text" * 10)
