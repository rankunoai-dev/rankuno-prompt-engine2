"""Which keyword a prompt's search demand belongs to (ADR 0034).

A tracked prompt is one of two things. It is a search query somebody typed
(`copier leasing near me`), in which case its own text has a volume. Or it is a
question nobody types into a search box word for word (`Which triple quadrupole
mass spectrometer should I buy for pesticide residue analysis?`), in which case
no vendor has a volume for it and the demand belongs to a shorter keyword
behind it.

So a prompt resolves to a keyword in a fixed order, and says which rule won:

1. `mapped`: the keyword an analyst assigned. Nothing else is consulted.
2. `pipeline`: the volume the prompt pipeline stored with the prompt.
3. `prompt`: the prompt's own text.
4. `seed`: the prompt's core keyword.

A later rule is used only once the earlier ones are known to hold nothing. A
prompt whose own text has not been looked up yet is "not looked up", even when
its core keyword already has a figure: showing the seed's volume first and the
prompt's own later would move a client's number for no reason they could see.

Rule 4 is where double counting starts. Fifty prompts imported under one core
keyword all resolve to it, and its volume is one market's demand, not fifty.
`Resolved.keyword` is what a total is de-duplicated on.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from typing import Final

from src.modules.enrichment.schemas import (
    KeywordVolume,
    LookupOutcome,
    PromptRef,
    Resolved,
    VolumeSource,
)

__all__ = ["MAX_PHRASE_CHARS", "candidates", "lookup_phrase", "resolve"]

MAX_PHRASE_CHARS: Final = 200
"""Longer than any keyword a vendor indexes; a longer text is never looked up."""

_APOSTROPHES: Final = str.maketrans({"\u2018": "'", "\u2019": "'", "\u02bc": "'", "`": "'"})
# Kept inside a keyword: letters, digits, and the marks that are part of a term
# (`lc-ms/ms`, `r&d`, `c++`, `c#`, `flynn's`, `3.5`). Everything else is spacing.
_NOT_KEYWORD: Final = re.compile(r"[^\w\s\-/'&+#.]", re.UNICODE)
# A full stop that is not between two letters or digits ends a sentence.
_LOOSE_DOT: Final = re.compile(r"(?<![^\W_])\.|\.(?![^\W_])")
_EDGE: Final = "-/'&."


def lookup_phrase(text: str) -> str:
    """The form a phrase is looked up and stored under.

    Lower case, typographic marks folded, sentence punctuation removed, spaces
    collapsed: what a person would type into a search box. `Which is better:
    LC-MS/MS or GC-MS?` becomes `which is better lc-ms/ms or gc-ms`. The result
    never contains a semicolon, which is the vendor's column separator.
    """
    folded = unicodedata.normalize("NFKC", text).translate(_APOSTROPHES).casefold()
    spaced = _LOOSE_DOT.sub(" ", _NOT_KEYWORD.sub(" ", folded).replace("_", " "))
    words = (word.strip(_EDGE) for word in spaced.split())
    return " ".join(word for word in words if word)


def candidates(prompt: PromptRef, mapped: str | None = None) -> list[tuple[str, VolumeSource]]:
    """The phrases that may hold this prompt's volume, in the order they are tried."""
    if mapped is not None:
        phrase = lookup_phrase(mapped)
        return [(phrase, "mapped")] if phrase else []
    own = lookup_phrase(prompt.prompt_text)
    seed = lookup_phrase(prompt.core_keyword)
    out: list[tuple[str, VolumeSource]] = []
    if own and len(own) <= MAX_PHRASE_CHARS:
        out.append((own, "prompt"))
    if seed and seed != own and len(seed) <= MAX_PHRASE_CHARS:
        out.append((seed, "seed"))
    return out


def resolve(
    prompt: PromptRef, volumes: Mapping[str, KeywordVolume], mapped: str | None = None
) -> Resolved:
    """The keyword behind `prompt` and the volume on file for it.

    Args:
        prompt: The prompt's text, core keyword and pipeline-stored volume.
        volumes: Stored lookups for the project's database, by looked-up phrase.
        mapped: The keyword an analyst assigned to the prompt, if any.
    """
    if mapped is None and prompt.stored_volume > 0:
        keyword = lookup_phrase(prompt.core_keyword) or lookup_phrase(prompt.prompt_text)
        return Resolved(
            keyword=keyword, source="pipeline", status="known", search_volume=prompt.stored_volume
        )
    tried = candidates(prompt, mapped)
    for phrase, source in tried:
        row = volumes.get(phrase)
        if row is None:
            # Not asked yet. Nothing further down the order may stand in for it.
            return Resolved(keyword=phrase, source=source, status="not_looked_up")
        if row.status is LookupOutcome.OK and row.search_volume > 0:
            return Resolved(
                keyword=phrase,
                source=source,
                status="known",
                search_volume=row.search_volume,
                fetched_at=row.fetched_at,
            )
    if not tried:
        return Resolved(keyword="", source="", status="no_data")
    phrase, source = tried[-1]
    return Resolved(keyword=phrase, source=source, status="no_data")
