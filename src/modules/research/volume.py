"""AI-adjusted search volume: a scaled search estimate, labelled as one (ADR 0033).

No vendor publishes how often a prompt is typed into an answer engine. The
figure the market shows as "AI volume" is a model: the monthly Google search
volume of the keyword behind the prompt, times a ratio for the platform. The
ratios below are the ones Ahrefs publishes, derived from its aggregated
referral-traffic data. They are not per country and carry no error bars.

So this number orders demand; it does not count it. It is called "AI-adjusted
search volume" wherever it is shown, the formula goes on the Method sheet, and
a prompt with no search volume on file gets no figure rather than a zero.
"""

from __future__ import annotations

from typing import Final

from src.integrations.schemas import Engine

__all__ = ["RATIOS_SOURCE", "ai_adjusted_volume", "is_search_query", "ratio_for"]

RATIOS_SOURCE: Final = (
    "Ahrefs, 'What is AI adjusted volume and how is it calculated', 3 September 2026"
)

# Google's surfaces have two ratios: one when the tracked text is a search
# query, one when it is a conversational prompt. The others have one.
_QUERY: Final[dict[Engine, float]] = {
    Engine.GOOGLE_AI_OVERVIEW: 1.00,
    Engine.GOOGLE_AI_MODE: 0.10,
}
_PROMPT: Final[dict[Engine, float]] = {
    Engine.GOOGLE_AI_OVERVIEW: 0.20,
    Engine.GOOGLE_AI_MODE: 0.05,
    Engine.CHATGPT_SEARCH: 0.115,
    Engine.GEMINI: 0.011,
    Engine.PERPLEXITY: 0.01,
    Engine.COPILOT: 0.0033,
}


def is_search_query(prompt_text: str, core_keyword: str) -> bool:
    """True when the tracked text is its own keyword, typed as a search and not asked."""
    return " ".join(prompt_text.split()).casefold() == " ".join(core_keyword.split()).casefold()


def ratio_for(engine: Engine, *, search_query: bool) -> float | None:
    """The published ratio for a platform, or None when none is published."""
    if search_query and engine in _QUERY:
        return _QUERY[engine]
    return _PROMPT.get(engine)


def ai_adjusted_volume(search_volume: int, engine: Engine, *, search_query: bool) -> int | None:
    """Monthly search volume of the parent keyword times the platform ratio.

    None when there is no search volume on file or no published ratio: an
    unknown is not a zero.
    """
    ratio = ratio_for(engine, search_query=search_query)
    if search_volume <= 0 or ratio is None:
        return None
    return round(search_volume * ratio)
