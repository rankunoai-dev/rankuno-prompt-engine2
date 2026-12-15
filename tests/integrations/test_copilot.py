"""Tests for the Microsoft Copilot connector (api.sh).

The payload below is reduced from a live Hong Kong call, not from the vendor's
example, which is a US query with no local publishers in it.
"""

from __future__ import annotations

import httpx
import pytest

from src.core.errors import UpstreamClientError
from src.core.locale import Locale
from src.integrations.copilot import CopilotClient, parse_copilot
from src.integrations.schemas import Engine

HK = {
    "prompt": "which insurers offer the best critical illness insurance in hong kong?",
    "answer_text": (
        "Manulife and Sun Life both rank highly for critical illness cover in Hong Kong."
    ),
    "answer_markdown": "**Manulife** and **Sun Life** both rank highly.",
    "citations": [
        {
            "title": "Best critical illness insurance in Hong Kong",
            "url": "https://alea.care/blog/best-critical-illness-insurance-in-hong-kong",
            "source": "Alea",
            "snippet": "A comparison of critical illness plans available locally.",
        },
        {
            "title": "Critical illness insurance",
            "url": "https://www.moneyhero.com.hk/zh/insurance/critical-illness-insurance",
            "source": "MoneyHero",
            "snippet": "MoneyHero compares HK critical illness products.",
        },
        {
            "title": "duplicate",
            "url": "https://alea.care/blog/best-critical-illness-insurance-in-hong-kong",
        },
        {"title": "no url", "source": "x"},
        "junk",
    ],
    "citation_count": 10,
    "search_queries": None,
    "related_questions": [],
    "model": "Gpt5Mini",
    "country": "HK",
    "cached": False,
    "credits_used": 1,
}


def _client(settings, payload, locale=None):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return payload if isinstance(payload, httpx.Response) else httpx.Response(200, json=payload)

    client = CopilotClient(settings, locale=locale, transport=httpx.MockTransport(handler))
    return client, seen


class TestRequest:
    def test_sends_the_prompt_country_and_key(self, settings):
        client, seen = _client(settings, HK, locale=Locale(country="HK", language="en"))
        client.ask("which insurers offer critical illness cover?")

        request = seen[0]
        assert request.url.host == "api.api.sh"
        assert request.url.path == "/copilot/v1/ask"
        assert request.url.params["prompt"] == "which insurers offer critical illness cover?"
        assert request.url.params["country"] == "HK"
        assert request.headers["x-api-key"] == settings.apish_api_key.get_secret_value()

    def test_always_asks_for_a_fresh_answer(self, settings):
        # A cached second answer is not a second observation; the same fault
        # once made a whole market's stability figures meaningless.
        client, seen = _client(settings, HK)
        client.ask("q")
        assert seen[0].url.params["fresh"] == "1"

    def test_truncates_an_over_long_prompt(self, settings):
        client, seen = _client(settings, HK)
        client.ask("x" * 3000)
        assert len(seen[0].url.params["prompt"]) == 2000

    def test_upstream_error_is_raised(self, settings):
        client, _ = _client(settings, httpx.Response(401, json={"error": "bad key"}))
        with pytest.raises(UpstreamClientError):
            client.ask("q")


class TestParsing:
    def test_engine_shaped_answer(self):
        answer = parse_copilot("q", HK)
        assert answer.engine is Engine.COPILOT
        assert answer.model == "Gpt5Mini"
        assert answer.web_triggered is True
        assert "Manulife" in answer.answer_text

    def test_dedupes_and_skips_unusable_citations(self):
        answer = parse_copilot("q", HK)
        assert [c.domain for c in answer.citations] == ["alea.care", "moneyhero.com.hk"]
        assert [c.position for c in answer.citations] == [1, 2]

    def test_keeps_the_source_passages(self):
        answer = parse_copilot("q", HK)
        assert len(answer.source_snippets) == 2
        assert answer.source_snippets[0].url.startswith("https://alea.care")

    def test_an_empty_payload_is_a_recorded_outcome(self):
        answer = parse_copilot("q", {})
        assert answer.web_triggered is False
        assert answer.citations == []

    def test_falls_back_to_markdown_when_plain_text_is_missing(self):
        answer = parse_copilot("q", {"answer_markdown": "**Manulife** leads."})
        assert "Manulife" in answer.answer_text
