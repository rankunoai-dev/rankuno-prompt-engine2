"""One call from a document to a named file (ADR 0038)."""

from __future__ import annotations

import re
import unicodedata

from src.modules.exporting.csv_file import render_csv
from src.modules.exporting.layout import Dress
from src.modules.exporting.pdf import render_pdf
from src.modules.exporting.schemas import ExportDocument, FileFormat
from src.modules.exporting.sheet import render_xlsx
from src.modules.exporting.word import render_docx

__all__ = ["file_name", "render"]


def render(document: ExportDocument, fmt: FileFormat, dress: Dress) -> bytes:
    """The document in the asked-for format."""
    if fmt is FileFormat.PDF:
        return render_pdf(document, dress)
    if fmt is FileFormat.DOCX:
        return render_docx(document, dress)
    if fmt is FileFormat.XLSX:
        return render_xlsx(document, dress)
    return render_csv(document)


def file_name(document: ExportDocument, fmt: FileFormat, dress: Dress) -> str:
    """A plain-ASCII name that sorts by date and cannot break a header or a path."""
    text = " ".join(t for t in (dress.client, document.title) if t)
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^A-Za-z0-9]+", "-", plain).strip("-").lower()[:80].strip("-") or "export"
    return f"{slug}-{dress.made_at:%Y-%m-%d}.{fmt.value}"
