"""Shared builders for the research tests: a client, an answer, a scripted judge."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from src.core.errors import IntegrationError
from src.integrations.anthropic_judge import StructuredReply
from src.integrations.schemas import Citation, Engine
from src.modules.prompt_tracking.schemas import AnswerSample, ClientProfile

NOW = datetime(2026, 12, 28, 9, tzinfo=UTC)
PROMPT_A = "aaaaaaaa00000001"
PROMPT_B = "bbbbbbbb00000002"
MODEL = "anthropic/claude-haiku-4.5"


@pytest.fixture
def client() -> ClientProfile:
    return ClientProfile(
        brand_name="Flynn's",
        aliases=["Flynn's Office Solutions", "Flynns"],
        domains=["flynns.com"],
        competitor_domains=["cds-yes.com"],
        competitor_names=["Complete Document Solutions"],
        lob="Copier Leasing NYC",
        seed_keywords=["copier leasing"],
    )


def make_sample(  # noqa: PLR0913 - a builder; every argument is one field of the answer
    text: str,
    *,
    prompt_id: str = PROMPT_A,
    engine: Engine = Engine.CHATGPT_SEARCH,
    minute: int = 0,
    run_id: str = "run1",
    domains: tuple[str, ...] = (),
    urls: tuple[str, ...] = (),
) -> AnswerSample:
    return AnswerSample(
        prompt_id=prompt_id,
        run_id=run_id,
        engine=engine,
        model="gpt",
        captured_at=NOW + timedelta(minutes=minute),
        web_triggered=True,
        client_cited=False,
        cited_domains=list(domains),
        citation_links=[
            Citation(url=u, domain=u.split("/")[2].removeprefix("www."), position=i)
            for i, u in enumerate(urls, start=1)
        ],
        answer_text=text,
    )


def brands(*items: tuple[str, str] | tuple[str, str, list[str]]) -> dict[str, Any]:
    """A judge reply: (name, kind) or (name, kind, spellings)."""
    return {
        "brands": [
            {"name": i[0], "kind": i[1], "as_written": i[2] if len(i) > 2 else [i[0]]}  # noqa: PLR2004
            for i in items
        ]
    }


class FakeJudge:
    """Replies from a script; records every call. An exception in the script is raised."""

    model = MODEL

    def __init__(self, *replies: Any, tokens: tuple[int, int] = (1000, 200)) -> None:
        self.replies = list(replies)
        self.calls: list[dict[str, Any]] = []
        self.tokens = tokens

    def classify(self, **kwargs: Any) -> StructuredReply:
        self.calls.append(kwargs)
        reply = self.replies.pop(0) if self.replies else {"brands": []}
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, StructuredReply):
            return reply
        return StructuredReply(
            data=reply,
            stop_reason="end_turn",
            model=MODEL,
            input_tokens=self.tokens[0],
            output_tokens=self.tokens[1],
        )


def outage() -> IntegrationError:
    return IntegrationError("openrouter", "503 from upstream")
