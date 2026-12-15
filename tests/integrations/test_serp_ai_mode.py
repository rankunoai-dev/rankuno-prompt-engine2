"""Tests for the Google AI Mode connector.

The payloads below are reduced from a live probe of SerpApi's `google_ai_mode`
engine across the three markets the connector was built for (US, CA, HK), not
from the published example, which is one level deep and shows no redirect
links. The shapes that actually broke a naive parser are the ones kept here:
nested lists, `reference_indexes` at three different depths, and
`google.com/goto` wrappers.
"""

from __future__ import annotations

import httpx
import pytest

from src.core.errors import UpstreamClientError
from src.core.locale import Locale
from src.integrations.schemas import Engine
from src.integrations.serp_ai_mode import GoogleAiModeClient, parse_ai_mode

ACLI = "https://www.acli.com/factbook"
INSURE = "https://www.insure.com/best-life-insurance-companies/"
GOTO = "https://www.google.com/goto?url=CAESYwHEIkXXRHP0vWXRMPnC4z9x9loG"

# US: reference_indexes on the block, plain links.
US = {
    "search_metadata": {"id": "m1", "status": "Success"},
    "text_blocks": [
        {"type": "paragraph", "snippet": "Group life insurance varies by employer size."},
        {"type": "heading", "snippet": "Top Employer Life Insurance Providers"},
        {
            "type": "list",
            "list": [
                {"snippet": "MetLife: large writer of group life.", "reference_indexes": [0]},
                {"snippet": "Unum: strong disability bundling."},
                "junk",
            ],
        },
        "junk",
    ],
    "references": [
        {"title": "Fact Book", "link": ACLI, "source": "ACLI", "index": 0},
        {"title": "Best life insurers", "link": INSURE, "source": "Insure.com", "index": 1},
        {"title": "no link", "source": "x", "index": 2},
    ],
    "reconstructed_markdown": "Group life insurance varies by employer size.\n\n## Top",
}

# CA: a list item that holds a further list, and one wrapped link whose
# `source` names the real site.
CA = {
    "text_blocks": [
        {
            "type": "list",
            "list": [
                {
                    "snippet": "Sun Life Financial",
                    "reference_indexes": [0],
                    "list": [
                        {"snippet": "Overview: top tier in Canada.", "reference_indexes": [1]},
                    ],
                }
            ],
        }
    ],
    "references": [
        {
            "title": "Top 100",
            "link": "https://reviews.canadastop100.com/x",
            "source": "Top100",
            "index": 0,
        },
        {"title": "Rates", "link": GOTO, "source": "WOWA.ca", "index": 1},
    ],
}

# HK: every link wrapped; one `source` is a hostname, one is a prose name.
HK = {
    "text_blocks": [{"type": "paragraph", "snippet": "AIA and Manulife lead group protection."}],
    "references": [
        {
            "title": "Asia insurers",
            "link": GOTO + "1",
            "source": "businessworldasia.com",
            "index": 0,
        },
        {"title": "Guide", "link": GOTO + "2", "source": "Insurance Asia News", "index": 1},
    ],
}


def _client(settings, payload, locale=None) -> tuple[GoogleAiModeClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return payload if isinstance(payload, httpx.Response) else httpx.Response(200, json=payload)

    client = GoogleAiModeClient(settings, locale=locale, transport=httpx.MockTransport(handler))
    return client, seen


class TestRequest:
    def test_asks_the_ai_mode_engine_with_the_locale(self, settings):
        client, seen = _client(settings, US, locale=Locale(country="HK", language="en"))
        client.ask("who leads group life in hong kong")

        assert len(seen) == 1
        params = seen[0].url.params
        assert params["engine"] == "google_ai_mode"
        assert params["q"] == "who leads group life in hong kong"
        assert params["gl"] == "hk"
        assert params["hl"] == "en"
        assert params["device"] == settings.serp_device
        assert params["api_key"] == "test-serpapi-key"

    def test_asks_for_a_fresh_result_not_the_vendor_cache(self, settings):
        # SerpApi serves an identical query from a one-hour cache. A live run
        # took two samples seconds apart and got byte-identical answers for all
        # 100 prompts, which made every stability figure meaningless.
        client, seen = _client(settings, US)
        client.ask("q")
        assert seen[0].url.params["no_cache"] == "true"

    def test_unwraps_a_readable_google_url_wrapper(self):
        payload = {
            "text_blocks": [{"type": "paragraph", "snippet": "x"}],
            "references": [
                {
                    "title": "Rates",
                    "link": "https://www.google.com/url?sa=i&url=https%3A%2F%2Fsunlife.ca%2Fa",
                    "source": "Sun Life",
                    "index": 0,
                }
            ],
        }
        citation = parse_ai_mode("q", payload).citations[0]
        assert citation.domain == "sunlife.ca"
        assert citation.resolved is True

    def test_upstream_error_is_raised(self, settings):
        client, _ = _client(settings, httpx.Response(401, json={"error": "bad key"}))
        with pytest.raises(UpstreamClientError):
            client.ask("q")

    def test_answer_is_engine_shaped_and_timed(self, settings):
        client, _ = _client(settings, US)
        answer = client.ask("q")

        assert answer.engine is Engine.GOOGLE_AI_MODE
        assert answer.model == "google_ai_mode"
        assert answer.latency_ms >= 0.0


class TestParsing:
    def test_prefers_the_reconstructed_markdown_for_the_answer(self):
        answer = parse_ai_mode("q", US)
        assert answer.answer_text.startswith("Group life insurance varies by employer size.")
        assert answer.web_triggered is True

    def test_falls_back_to_joined_blocks_when_markdown_is_absent(self):
        answer = parse_ai_mode("q", HK)
        assert "AIA and Manulife lead group protection." in answer.answer_text

    def test_skips_references_without_a_link_and_dedupes(self):
        answer = parse_ai_mode("q", US)
        assert [c.domain for c in answer.citations] == ["acli.com", "insure.com"]
        assert [c.position for c in answer.citations] == [1, 2]

    def test_walks_nested_lists_for_text_and_claims(self):
        answer = parse_ai_mode("q", CA)
        # The inner list item is two levels down; a one-level walk would lose it.
        assert "Overview: top tier in Canada." in answer.answer_text
        sentences = {c.sentence for c in answer.citation_claims}
        assert "Sun Life Financial" in sentences
        assert "Overview: top tier in Canada." in sentences

    def test_recovers_the_real_domain_from_source_behind_a_redirect(self):
        answer = parse_ai_mode("q", CA)
        wrapped = [c for c in answer.citations if "goto" in c.url][0]
        assert wrapped.domain == "wowa.ca"
        # Still flagged: the URL is a redirect, so the resolver may yet correct it.
        assert wrapped.resolved is False

    def test_a_prose_source_cannot_be_a_domain_and_stays_unresolved(self):
        answer = parse_ai_mode("q", HK)
        by_domain = {c.domain for c in answer.citations}
        assert "businessworldasia.com" in by_domain
        assert "google.com" in by_domain  # "Insurance Asia News" is not a hostname
        assert all(c.resolved is False for c in answer.citations)

    def test_an_empty_payload_is_a_recorded_outcome_not_an_error(self):
        answer = parse_ai_mode("q", {})
        assert answer.web_triggered is False
        assert answer.citations == []
        assert answer.answer_text == ""

    def test_junk_blocks_and_references_are_ignored(self):
        answer = parse_ai_mode("q", {"text_blocks": ["junk", 3, None], "references": ["junk", 7]})
        assert answer.web_triggered is False

    def test_claims_point_at_the_reference_index_not_the_order(self):
        answer = parse_ai_mode("q", US)
        claim = next(c for c in answer.citation_claims if c.sentence.startswith("MetLife"))
        assert claim.url == ACLI  # index 0, not position 1
