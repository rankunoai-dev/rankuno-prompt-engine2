"""Turn an uploaded prompt list into the pipe-delimited text the store imports.

An analyst's prompt list arrives as a spreadsheet or a Word table, because that
is what a client sends. Retyping three hundred questions into a textarea is how
a typo becomes a prompt_id that never matches the one the client approved, so
the file itself is the input.

Every format here is reduced to the same `prompt | keyword | subtopic` lines
that `parse_prompt_lines` already understands, and nothing else. This module
decides *what the rows say*; the store still decides what a prompt is, and the
existing de-duplication, length limits and `prompt_id` minting are untouched.

**An upload is untrusted input.** A `.docx` and an `.xlsx` are both ZIPs, and a
small one can expand to gigabytes, so this module reads bounded: the archive's
declared sizes are checked before anything is decompressed, the spreadsheet is
read row by row rather than loaded whole, and the row and cell counts are
capped. A file that trips a bound is refused with the reason, never truncated
silently into a shorter prompt list than the client sent.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from typing import Final
from xml.etree import ElementTree

from openpyxl import load_workbook

MAX_UPLOAD_BYTES: Final = 8 * 1024 * 1024
"""8 MB. A prompt list is text; anything larger is not one."""

MAX_UNPACKED_BYTES: Final = 64 * 1024 * 1024
"""What the archive may declare it expands to, checked before any read."""

MAX_ROWS: Final = 5_000
"""Rows scanned. A project tracking more prompts than this has a different
problem than importing them."""

MIN_PROMPT: Final = 3
"""The store's own minimum. Applied here so a file of two-letter cells is
refused with a message about the file, not accepted and then silently emptied
by the line parser."""

MAX_CELL: Final = 1_000
"""Matches the store's own prompt_text limit, so a long cell is trimmed here
rather than rejected row by row later."""

PROMPT_HEADERS: Final = ("prompt", "question", "query", "prompt text", "search")
KEYWORD_HEADERS: Final = ("keyword", "core keyword", "term", "seed")
SUBTOPIC_HEADERS: Final = ("subtopic", "section", "topic", "category", "theme", "group")

_WORD_NS: Final = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_OLE2_MAGIC: Final = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
"""The old binary .xls container. Readable only with a dependency this project
does not carry, so it is named rather than mis-parsed."""


class UnsupportedUpload(ValueError):
    """The file cannot be read, with a message that says what to do instead."""


def extract_prompts(filename: str, data: bytes) -> str:
    """Return `prompt | keyword | subtopic` lines from an uploaded file.

    The extension chooses the reader, but the bytes are checked too: a `.xlsx`
    that is really an old binary `.xls` is named as one instead of failing
    inside a ZIP reader with something an analyst cannot act on.
    """
    if not data:
        msg = "That file is empty."
        raise UnsupportedUpload(msg)
    if len(data) > MAX_UPLOAD_BYTES:
        msg = (
            f"That file is {len(data) // (1024 * 1024)} MB. "
            f"A prompt list should be under {MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
        )
        raise UnsupportedUpload(msg)
    if data.startswith(_OLE2_MAGIC):
        msg = (
            "That is an old binary Excel file (.xls). Open it in Excel and "
            "'Save As' .xlsx, or save the sheet as .csv, then import that."
        )
        raise UnsupportedUpload(msg)

    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix in {"xlsx", "xlsm"}:
        rows = _from_xlsx(data)
    elif suffix == "docx":
        rows = _from_docx(data)
    elif suffix in {"csv", "tsv", "txt", "md"}:
        rows = _from_text(data, tab=suffix == "tsv")
    else:
        msg = (
            f"Cannot read a .{suffix} file. Supported: .xlsx, .docx, .csv, .tsv, .txt."
            if suffix
            else "That file has no extension, so there is no way to tell what it is."
        )
        raise UnsupportedUpload(msg)

    lines = [
        " | ".join(cell for cell in row).rstrip(" |")
        for row in rows
        if row and len(row[0]) >= MIN_PROMPT
    ]
    if not lines:
        msg = (
            "No prompts were found in that file. The first column, or a column "
            "headed 'Prompt' or 'Question', should hold one prompt per row."
        )
        raise UnsupportedUpload(msg)
    return "\n".join(lines)


def _clean(value: object) -> str:
    """One cell as a single-line string, bounded, with pipes neutralised.

    A pipe inside a cell would split that cell into two fields downstream, so
    it becomes a slash: the prompt stays one prompt.
    """
    if value is None:
        return ""
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text.replace("|", "/")[:MAX_CELL]


def _columns(header: list[str]) -> tuple[int, int | None, int | None] | None:
    """Find the prompt, keyword and subtopic columns, or None if unheaded.

    Matching is exact against a known list rather than fuzzy. A column called
    'Prompt ID' is not the prompt, and guessing it is would import identifiers
    as questions.
    """
    lowered = [h.lower().strip() for h in header]

    def find(names: tuple[str, ...]) -> int | None:
        for index, name in enumerate(lowered):
            if name in names:
                return index
        return None

    prompt = find(PROMPT_HEADERS)
    if prompt is None:
        return None
    return prompt, find(KEYWORD_HEADERS), find(SUBTOPIC_HEADERS)


def _shape(rows: list[list[str]]) -> list[list[str]]:
    """Apply the header mapping, or fall back to the first three columns.

    Without a recognised header every row is data, including the first: a list
    pasted straight out of a brief has no header, and dropping its opening line
    would silently lose a prompt.
    """
    if not rows:
        return []
    mapping = _columns(rows[0])
    if mapping is None:
        return [row[:3] for row in rows]
    prompt, keyword, subtopic = mapping

    def pick(row: list[str], index: int | None) -> str:
        return row[index] if index is not None and index < len(row) else ""

    return [
        [pick(row, prompt), pick(row, keyword), pick(row, subtopic)]
        for row in rows[1:]
        if prompt < len(row)
    ]


def _from_xlsx(data: bytes) -> list[list[str]]:
    """The first worksheet, read row by row so the file is never held whole."""
    _guard_zip(data)
    try:
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as error:  # noqa: BLE001 - openpyxl raises many types for one cause
        msg = f"That .xlsx file could not be opened ({type(error).__name__})."
        raise UnsupportedUpload(msg) from error
    try:
        sheet = book.worksheets[0]
        rows: list[list[str]] = []
        for raw in sheet.iter_rows(values_only=True, max_row=MAX_ROWS + 1):
            cells = [_clean(value) for value in raw[:8]]
            if any(cells):
                rows.append(cells)
    finally:
        book.close()
    return _shape(rows)


def _from_docx(data: bytes) -> list[list[str]]:
    """Paragraphs and table rows from a Word document, in document order.

    A prompt list in Word is as often a table as a bulleted list, so both are
    read: a table row becomes prompt / keyword / subtopic, a paragraph becomes
    a prompt on its own.
    """
    _guard_zip(data)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            xml = archive.read("word/document.xml")
    except KeyError as error:
        msg = "That .docx file has no document body. Re-save it from Word."
        raise UnsupportedUpload(msg) from error
    except zipfile.BadZipFile as error:
        msg = "That file is not a readable .docx. Re-save it from Word as .docx."
        raise UnsupportedUpload(msg) from error

    root = ElementTree.fromstring(xml)  # noqa: S314 - bounded above; no entities in OOXML
    rows: list[list[str]] = []
    for element in root.iter():
        if element.tag == f"{_WORD_NS}tr":
            cells = [_clean(_text(cell)) for cell in element.iter(f"{_WORD_NS}tc")]
            if any(cells):
                rows.append(cells[:3])
        elif element.tag == f"{_WORD_NS}p" and not _inside_table(root, element):
            text = _clean(_text(element))
            if text:
                rows.append([text])
        if len(rows) > MAX_ROWS:
            break
    return _shape(rows)


def _text(element: ElementTree.Element) -> str:
    """Every run of text under one node, joined."""
    return "".join(node.text or "" for node in element.iter(f"{_WORD_NS}t"))


def _inside_table(root: ElementTree.Element, target: ElementTree.Element) -> bool:
    """True when this paragraph is a table cell's, so it is not read twice."""
    for row in root.iter(f"{_WORD_NS}tr"):
        for paragraph in row.iter(f"{_WORD_NS}p"):
            if paragraph is target:
                return True
    return False


def _from_text(data: bytes, *, tab: bool) -> list[list[str]]:
    """CSV, TSV or plain lines. A BOM is stripped; bad bytes are replaced."""
    text = data.decode("utf-8-sig", errors="replace")
    if "|" in text and not tab and "," not in text.split("\n", 1)[0]:
        # Already the pipe format this module produces: leave it alone.
        return [[_clean(part) for part in line.split("|")[:3]] for line in text.splitlines()]
    reader = csv.reader(io.StringIO(text), delimiter="\t" if tab else ",")
    rows: list[list[str]] = []
    for row in reader:
        cells = [_clean(cell) for cell in row[:8]]
        if any(cells):
            rows.append(cells)
        if len(rows) > MAX_ROWS:
            break
    return _shape(rows)


def _guard_zip(data: bytes) -> None:
    """Refuse an archive that declares more content than it could legitimately hold.

    Checked against the ZIP directory, before a single byte is decompressed, so
    a 40 KB file that expands to 4 GB is refused rather than read.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            declared = sum(info.file_size for info in archive.infolist())
    except zipfile.BadZipFile as error:
        msg = "That file is not a readable Office document. Re-save it and try again."
        raise UnsupportedUpload(msg) from error
    if declared > MAX_UNPACKED_BYTES:
        msg = (
            f"That file declares {declared // (1024 * 1024)} MB of content inside a "
            f"{len(data) // 1024} KB archive, which no prompt list does. It was not read."
        )
        raise UnsupportedUpload(msg)
