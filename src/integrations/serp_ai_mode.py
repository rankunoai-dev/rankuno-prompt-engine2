"""SerpApi connector for Google AI Mode (ADR 0027).

AI Mode is a different Google surface from the AI Overview: a conversational
answer rendered in place of the ten links, not a panel above them. SerpApi
serves it under its own `google_ai_mode` engine, so it is a second call and a
second billed search, not a free rider on the SERP call the AI Overview comes
from. It returns no organic ranking either, which is why organic rank keeps
coming from `GOOGLE_AI_OVERVIEW`.

The payload was probed live across the three markets this was built for before
a line of this parser was written, and it differs from the published docs in
three ways that matter:

* **Blocks nest.** `text_blocks[]` holds `paragraph`, `heading` and `list`
  blocks, a `list` block holds `list[]` items, and an item may hold a further
  `list[]` of its own. The published example is one level deep; Canada came
  back two. The walk here is recursive for that reason.
* **`reference_indexes` moves.** It sits on a block in one market, on a list
  item in another, and was absent altogether from the Canadian response. It is
  read wherever it appears and its absence is not an error.
* **Links arrive wrapped.** Many `references[].link` values are
  `https://www.google.com/goto?url=<opaque>` redirects. The opaque part is not
  a URL, so it cannot be unwrapped locally. Every Hong Kong citation in the
  probe was wrapped, so attributing those to `google.com` would have made the
  whole market unreadable. `references[].source` usually carries the real site
  ("businessworldasia.com"), so it is preferred when it looks like a hostname,
  exactly as the Gemini connector prefers the API's own domain over the
  redirect host. What is left is marked `resolved=False` for `RedirectResolver`
  to follow under the SSRF and robots policy, or to be reported as unresolved.

Web-trigger definition: AI Mode returned an answer — any text block or any
reference. A query that renders no AI Mode answer is a recorded outcome, not a
failure.
"""

from __future__ import annotations

import time
from typing import Any, ClassVar

import httpx

from src.core.config import Settings
from src.core.domains import registrable_domain, unwrap_redirect
from src.core.locale import Locale
from src.core.logger import get_logger
from src.integrations.base_client import BaseAPIClient
from src.integrations.http import check_response, json_client, parse_json
from src.integrations.schemas import Citation, CitationClaim, Engine, EngineAnswer

__all__ = ["GOTO_HOST", "GoogleAiModeClient", "parse_ai_mode"]

_logger = get_logger("integrations.serp_ai_mode")

#: Google's click-tracking wrapper. The `url=` payload is opaque, not a URL.
GOTO_HOST = "www.google.com/goto"

_MIN_TIMEOUT_S = 90.0  # the probe saw 9 s typical; AI Mode can be much slower
_MAX_CLAIM_CHARS = 600  # CitationClaim.sentence is capped there


class GoogleAiModeClient(BaseAPIClient):
    """Asks Google AI Mode for one query through SerpApi.

    Shares `serpapi.search` with `SerpApiClient`, so both throttle against one
    quota bucket and trip one circuit breaker: they are the same vendor key and
    the same plan allowance.
    """

    service_name: ClassVar[str] = "serpapi"
    rate_limit_key: ClassVar[str] = "serpapi.search"
    requests_per_minute: ClassVar[int] = 60
    base_url: ClassVar[str] = "https://serpapi.com/search.json"

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        locale: Locale | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        """Build a client; see `BaseAPIClient`. `locale` defaults to the settings one."""
        super().__init__(settings)
        self._locale = locale or self._settings.default_locale()
        self._transport = transport
        self._api_key: str | None = None
        self._http: httpx.Client | None = None

    def authenticate(self) -> None:
        """Read the key and open the shared HTTP client."""
        self._api_key = self._settings.require("serp_api_key")
        timeout = max(float(self._settings.default_timeout_s), _MIN_TIMEOUT_S)
        self._http = json_client(timeout_s=timeout, transport=self._transport)

    def ask(self, prompt: str) -> EngineAnswer:
        """Run `prompt` through AI Mode and normalise the answer."""
        if self._http is None or self._api_key is None:
            self.authenticate()
        assert self._http is not None  # noqa: S101 - narrowed by authenticate()
        params: dict[str, str | None] = {
            "engine": "google_ai_mode",
            "q": prompt,
            "gl": self._locale.country.lower(),
            "hl": self._locale.language,
            "location": self._locale.serp_location,
            "device": self._settings.serp_device,
            "no_cache": "true" if self._settings.serp_no_cache else None,
            "api_key": self._api_key,
        }
        started = time.perf_counter()
        payload = self.call(
            "google_ai_mode",
            lambda: self._get(params),
            estimated_cost_usd=self._settings.cost_serpapi_call_usd,
        )
        self.note_usage(
            model="google_ai_mode",
            search_calls=1,
            modelled_cost_usd=self._settings.cost_serpapi_call_usd,
        )
        answer = parse_ai_mode(prompt, payload)
        answer.latency_ms = (time.perf_counter() - started) * 1000.0
        _logger.info(
            "ai_mode_answer",
            extra={
                "web_triggered": answer.web_triggered,
                "citations": len(answer.citations),
                "unresolved": sum(not c.resolved for c in answer.citations),
            },
        )
        return answer

    # -- internals ---------------------------------------------------------

    def _get(self, params: dict[str, str | None]) -> dict[str, Any]:
        """One GET against SerpApi with status and JSON checks."""
        assert self._http is not None  # noqa: S101 - callers authenticate first
        response = self._http.get(self.base_url, params=params)
        check_response(self.service_name, response)
        payload = parse_json(self.service_name, response)
        error = payload.get("error")
        if isinstance(error, str) and error and "hasn't returned any results" not in error:
            _logger.warning("ai_mode_reported_error", extra={"error": error[:200]})
        return payload


def _looks_like_host(value: str) -> bool:
    """True for `businessworldasia.com`, false for `The American Council of Life Insurers`."""
    candidate = value.strip()
    return bool(candidate) and " " not in candidate and "." in candidate


def _reference_citation(ref: dict[str, Any], position: int) -> Citation | None:
    """One `references[]` entry as a `Citation`, unwrapping what can be unwrapped."""
    raw = str(ref.get("link") or "").strip()
    if not raw:
        return None
    # Some AI Mode links are the readable `url?...url=` wrapper rather than the
    # opaque `goto?url=` one; take the destination whenever it is there.
    link = unwrap_redirect(raw)
    if link != raw:
        domain = registrable_domain(link)
        if domain:
            return Citation(
                url=link,
                domain=domain,
                title=str(ref.get("title") or "").strip() or None,
                position=position,
            )
    source = str(ref.get("source") or "").strip()
    title = str(ref.get("title") or "").strip() or None
    wrapped = GOTO_HOST in link
    if wrapped:
        # The redirect payload is opaque; `source` is the only honest signal.
        if _looks_like_host(source):
            domain = registrable_domain(source) or source.lower()
            return Citation(url=link, domain=domain, title=title, position=position, resolved=False)
        host = registrable_domain(link) or "google.com"
        return Citation(url=link, domain=host, title=title, position=position, resolved=False)
    domain = registrable_domain(link)
    if not domain:
        return None
    return Citation(url=link, domain=domain, title=title, position=position)


def _walk(node: Any, texts: list[str], uses: list[tuple[str, list[int]]]) -> None:
    """Collect every snippet and the reference indexes attached to it, at any depth."""
    if isinstance(node, list):
        for child in node:
            _walk(child, texts, uses)
        return
    if not isinstance(node, dict):
        return
    snippet = node.get("snippet")
    text = str(snippet).strip() if snippet else ""
    if text:
        texts.append(text)
    indexes = node.get("reference_indexes")
    if text and isinstance(indexes, list):
        wanted = [i for i in indexes if isinstance(i, int)]
        if wanted:
            uses.append((text, wanted))
    for key in ("list", "text_blocks"):
        if key in node:
            _walk(node[key], texts, uses)


def parse_ai_mode(prompt: str, payload: dict[str, Any]) -> EngineAnswer:
    """Normalise a `google_ai_mode` payload into an `EngineAnswer`.

    Pure, so the shapes the live probe found are covered by fixtures rather
    than by a paid call.
    """
    blocks = payload.get("text_blocks")
    texts: list[str] = []
    uses: list[tuple[str, list[int]]] = []
    _walk(blocks if isinstance(blocks, list) else [], texts, uses)

    markdown = str(payload.get("reconstructed_markdown") or "").strip()
    answer_text = markdown or "\n\n".join(texts)

    citations: list[Citation] = []
    by_index: dict[int, Citation] = {}
    seen: set[str] = set()
    for order, ref in enumerate(payload.get("references") or []):
        if not isinstance(ref, dict):
            continue
        citation = _reference_citation(ref, len(citations) + 1)
        if citation is None or citation.url in seen:
            continue
        seen.add(citation.url)
        citations.append(citation)
        index = ref.get("index")
        by_index[index if isinstance(index, int) else order] = citation

    claims: list[CitationClaim] = []
    for text, indexes in uses:
        for index in indexes:
            target = by_index.get(index)
            if target is None:
                continue
            claims.append(CitationClaim(url=target.url, sentence=text[:_MAX_CLAIM_CHARS]))

    return EngineAnswer(
        engine=Engine.GOOGLE_AI_MODE,
        model="google_ai_mode",
        prompt=prompt,
        answer_text=answer_text,
        web_triggered=bool(texts or citations),
        citations=citations,
        citation_claims=claims,
    )
