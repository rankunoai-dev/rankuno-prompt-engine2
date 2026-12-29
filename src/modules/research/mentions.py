"""Mention sentences read from stored text, with the project's rulings applied.

The tracker finds mention sentences at capture, for the brand and the
competitors a project lists that day. Two things change afterwards: an analyst
accepts a discovered brand as a rival, and an alias ruling says two spellings
are one company. Neither reaches the sentences stored at capture.

`mentions_in` reads the text again against `entities_for`, the same list the
competitor matrix and the visibility overview count from, so a sentence is a
mention here exactly when those views say the answer names the brand. One
sentence gives one mention per brand whichever of its spellings it uses, and
the text is read as research reads it (`clean_text`): emphasis removed and a
brand inside a web address not counted as said.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Final

from src.modules.prompt_tracking.mentions import CLIENT, split_sentences, term_regex
from src.modules.prompt_tracking.schemas import AnswerSample, ClientProfile, MentionSnippet
from src.modules.research.brands import clean_text
from src.modules.research.matrix import Entity, entities_for
from src.modules.research.schemas import BrandDecision

__all__ = ["mentions_in", "samples_with_mentions"]

_SNIPPET_CHARS: Final = 600


def _patterns(entities: Sequence[Entity]) -> list[tuple[re.Pattern[str], str, str]]:
    """(pattern, spelling, stored entity), longest spelling first so it is the one reported."""
    terms = [
        (term, CLIENT if entity.origin == "client" else entity.label)
        for entity in entities
        for term in entity.terms
        if term.strip()
    ]
    terms.sort(key=lambda pair: (-len(pair[0]), pair[0]))
    return [
        (re.compile(rf"(?<!\w){term_regex(term)}(?!\w)", re.I), term, stored)
        for term, stored in terms
    ]


def mentions_in(text: str, entities: Sequence[Entity]) -> list[MentionSnippet]:
    """Sentences of `text` naming any of `entities`, one per sentence and brand.

    The client is stored as `client`, every other brand under the name it is
    shown by, which is what the judgement rows of a crawl already use for a
    configured competitor.
    """
    cleaned = clean_text(text)
    if not cleaned:
        return []
    patterns = _patterns(entities)
    found: list[MentionSnippet] = []
    for sentence in split_sentences(cleaned):
        seen: set[str] = set()
        for pattern, term, stored in patterns:
            if stored in seen or not pattern.search(sentence):
                continue
            seen.add(stored)
            found.append(
                MentionSnippet(entity=stored, term=term, snippet=sentence[:_SNIPPET_CHARS])
            )
    return found


def samples_with_mentions(
    samples: Sequence[AnswerSample],
    client: ClientProfile,
    decisions: Sequence[BrandDecision],
) -> list[AnswerSample]:
    """Copies of `samples` carrying the mention sentences their text holds today.

    The copies also carry the cleaned text, so the sentence before and after a
    mention are found in the text the mention came from. Nothing is written
    back: the stored answers keep what capture recorded.
    """
    entities = entities_for(client, decisions)
    out: list[AnswerSample] = []
    for sample in samples:
        cleaned = clean_text(sample.answer_text or "")
        out.append(
            sample.model_copy(
                update={"answer_text": cleaned, "mentions": mentions_in(cleaned, entities)}
            )
        )
    return out
