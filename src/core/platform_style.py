"""The order and the colour of each AI platform, for every drawing (ADR 0036).

One table for the executive PDF and the workbooks' native charts, mirrored
from the app (`ENGINE_ORDER` in `ui/src/components/viz/palette.ts`,
`ENGINE_COLOR` in `ui/src/app/theme.ts`). `tests/core/test_xlsx_charts.py`
reads those two files and fails when a copy here falls out of step, so a
platform is the same colour, in the same place, on screen, on paper and in a
spreadsheet.

Platforms are named by the value of `Engine`, as plain strings: this module
sits below the integrations and must not import them. Colours are hex without
the leading `#`.
"""

from __future__ import annotations

from typing import Final

__all__ = ["ENGINE_COLOR", "ENGINE_ORDER", "NEUTRAL", "engine_color", "engine_rank"]

#: The order every table and chart lists platforms in.
ENGINE_ORDER: Final[tuple[str, ...]] = (
    "GOOGLE_AI_OVERVIEW",
    "CHATGPT_SEARCH",
    "PERPLEXITY",
    "COPILOT",
    "GOOGLE_AI_MODE",
    "GEMINI",
)

#: One colour per platform. Change it in the app's theme and here together.
ENGINE_COLOR: Final[dict[str, str]] = {
    "GOOGLE_AI_OVERVIEW": "2A78D6",
    "CHATGPT_SEARCH": "EB6834",
    "PERPLEXITY": "1BAF7A",
    "COPILOT": "D99A00",
    "GOOGLE_AI_MODE": "D95F9A",
    "GEMINI": "7C6CE0",
}

#: Everything that has no colour of its own, and "nobody".
NEUTRAL: Final = "B8BFCA"


def engine_rank(engine: str) -> int:
    """Where a platform sits in the fixed order; an unknown one goes last."""
    return ENGINE_ORDER.index(engine) if engine in ENGINE_ORDER else len(ENGINE_ORDER)


def engine_color(engine: str) -> str:
    """The platform's colour; a platform nobody has coloured yet is neutral."""
    return ENGINE_COLOR.get(engine, NEUTRAL)
