"""One value, as paper prints it and as a spreadsheet stores it (ADR 0038).

Every renderer goes through here, so a rate reads the same in the PDF and the
Word file, and text from outside is made safe in one place.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, date, datetime
from typing import Final
from urllib.parse import urlsplit

from src.modules.exporting.schemas import Cell, Column, ColumnKind, Link, Rate

__all__ = [
    "PAPER_CELL_LIMIT",
    "clean",
    "clip",
    "latin",
    "number_of",
    "parse_moment",
    "printed",
    "range_text",
    "safe_url",
]

PAPER_CELL_LIMIT: Final = 1200
"""Past this a page table stops being readable; the whole text is in Excel."""

# Control characters and lone surrogates: XML refuses them, so one bad byte in
# an engine's answer would make Word and Excel reject the whole file.
_CONTROL: Final = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")

_LATIN: Final = str.maketrans(
    {
        "→": "->",
        "←": "<-",
        "↔": "<->",
        "≥": ">=",
        "≤": "<=",
        "≈": "~",
        "≠": "!=",
        "−": "-",
        "‑": "-",
        "‐": "-",
        "―": "—",
        "▲": "up ",
        "▼": "down ",
        "△": "",
        "★": "*",
        "☆": "*",
        "✓": "Yes",
        "✔": "Yes",
        "✅": "Yes",
        "✗": "No",
        "❌": "No",
        "●": "•",
        "■": "•",
        "▪": "•",
        "\u2009": " ",
        "\u202f": " ",
        "\u2002": " ",
        "\u2003": " ",
        "\u200b": "",
        "\u200c": "",
        "\u200d": "",
        "\ufeff": "",
        "\ufe0f": "",
    }
)


def clean(text: str) -> str:
    """`text` without the characters an office file cannot hold."""
    return _CONTROL.sub("", text)


def latin(text: str) -> str:
    """`text` in the characters the PDF's built-in fonts can draw.

    The built-in fonts keep the file small and need nothing installed, but they
    draw a black box for anything outside Western European. An accent they lack
    is dropped from its letter; a script they lack becomes `?`, never a box.
    """
    text = clean(text).translate(_LATIN)
    try:
        text.encode("cp1252")
    except UnicodeEncodeError:
        out: list[str] = []
        for char in text:
            if char.encode("cp1252", "ignore"):
                out.append(char)
                continue
            base = unicodedata.normalize("NFKD", char).encode("cp1252", "ignore").decode("cp1252")
            out.append(base or ("?" if char.isalnum() else ""))
        text = "".join(out)
    return text


def clip(text: str, limit: int = PAPER_CELL_LIMIT) -> str:
    """`text`, cut at `limit` with a pointer to where the rest is."""
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "… (cut here; the Excel file has the full text)"


def safe_url(url: str) -> str | None:
    """`url` when a reader may be sent there, else `None`.

    A `javascript:` or `file:` target inside a client document would run or
    open on the reader's machine.
    """
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    return clean(url.strip()) if parts.scheme in {"http", "https"} and parts.netloc else None


def parse_moment(value: object) -> datetime | date | None:
    """An ISO date or time as the UTC moment it names, or `None`."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        if len(text) == 10:  # noqa: PLR2004 - YYYY-MM-DD, a day with no zone to shift it
            return date.fromisoformat(text)
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def number_of(value: Cell) -> float | None:
    """The number a chart draws for a cell; `None` leaves a gap, never a zero."""
    if isinstance(value, Rate):
        return value.rate
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _percent(value: float, decimals: int) -> str:
    # The app rounds halves up; Python rounds them to even, and 12.5% would
    # then read 12% in the file and 13% on the screen it was saved from.
    scaled = value * 100
    if decimals == 0:
        return f"{int(scaled + 0.5) if scaled >= 0 else -int(-scaled + 0.5)}%"
    return f"{scaled:.{decimals}f}%"


def range_text(rate: Rate) -> str:
    """The stored 95% range, or an empty string when none was stored."""
    if rate.low is None or rate.high is None:
        return ""
    return f"95% range {_percent(rate.low, 0)[:-1]}–{_percent(rate.high, 0)}"


def _rate(rate: Rate, decimals: int, blank: str) -> str:
    share = None if rate.rate is None else _percent(rate.rate, decimals)
    if rate.hits is not None and rate.total is not None:
        counts = f"{rate.hits:,} of {rate.total:,}"
        text = f"{share} ({counts})" if share else counts
    elif rate.hits is not None:
        text = f"{rate.hits:,} ({share})" if share else f"{rate.hits:,}"
    elif share and rate.total is not None:
        text = f"{share} (of {rate.total:,})"
    else:
        text = share or blank
    band = range_text(rate)
    return f"{text}\n{band}" if band else text


def _moment(value: str, kind: ColumnKind) -> str:
    moment = parse_moment(value)
    if moment is None:
        return clean(value)
    if isinstance(moment, datetime) and kind is ColumnKind.DATETIME:
        return f"{moment.day} {moment:%b %Y, %H:%M} UTC"
    return f"{moment.day} {moment:%b %Y}"


def printed(value: Cell, column: Column) -> str:
    """The cell as a page prints it."""
    kind = column.kind
    if value is None or value == "" or value == []:
        return column.blank
    if isinstance(value, Rate):
        return _rate(value, column.decimals, column.blank)
    if isinstance(value, Link):
        return clean(value.text)
    if isinstance(value, list):
        return ", ".join(clean(item) for item in value)
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, int | float):
        if kind is ColumnKind.PERCENT:
            return _percent(float(value), column.decimals)
        if kind is ColumnKind.USD:
            return f"{'-' if value < 0 else ''}${abs(value):,.{column.decimals or 2}f}"
        return f"{value:,.{column.decimals}f}"
    if kind in {ColumnKind.DATE, ColumnKind.DATETIME}:
        return _moment(value, kind)
    return clean(value)
