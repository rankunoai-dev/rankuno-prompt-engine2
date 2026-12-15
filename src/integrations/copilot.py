"""Microsoft Copilot Search, through api.sh (ADR 0028).

Copilot matters for markets OpenAI does not serve. ChatGPT is not officially
available in Hong Kong, so a ChatGPT column there measures a surface local
buyers cannot legitimately reach; Copilot is available and is the honest
substitute.

There is no first-party Copilot API, so this goes through api.sh, which asks
`bing.com` Copilot Search as a logged-out visitor and returns the answer plus
the sources it cited. That is one more hop than the other connectors have, and
it is recorded here rather than hidden: the model string is reported by api.sh
(`Gpt5Mini` at the time of writing), not chosen by us, and it can change under
the product without notice. `model_shifts` in the pipeline is what catches that.

Three behaviours were measured against the live endpoint before this was
written, because the published docs were not specific enough to build on:

* **`country` works and genuinely localises.** A Hong Kong call returned HK
  publishers (`moneyhero.com.hk`, `brokers.hk`, `alea.care`) rather than the
  US sources the default would give.
* **Answers are slow**: 10-40 s, with the docs allowing up to 90 s. The timeout
  here is generous for that reason, and Copilot is the pacing item in any run
  that includes it.
* **The documented 24-hour cache did not fire** on an immediate repeat of an
  identical query - two calls returned different text and `cached: false`.
  `fresh=1` is sent anyway. It costs the same single credit, and a silently
  cached second sample is exactly the fault that made a Google capture's whole
  stability figure meaningless once already.

`search_queries` is always null on this route and `related_questions` always
empty, so the fan-out layer other engines provide is simply absent here.
"""

from __future__ import annotations

import time
from typing import Any, ClassVar

import httpx

from src.core.config import Settings
from src.core.domains import registrable_domain
from src.core.locale import Locale
from src.core.logger import get_logger
from src.integrations.base_client import BaseAPIClient
from src.integrations.http import check_response, json_client, parse_json
from src.integrations.schemas import Citation, Engine, EngineAnswer, SourceSnippet

__all__ = ["CopilotClient", "parse_copilot"]

_logger = get_logger("integrations.copilot")

#: Observed 10-40 s; the vendor documents up to about 90 s.
_MIN_TIMEOUT_S = 120.0

#: api.sh rejects a prompt longer than this.
_MAX_PROMPT_CHARS = 2000


class CopilotClient(BaseAPIClient):
    """Asks Microsoft Copilot Search for one prompt through api.sh."""

    service_name: ClassVar[str] = "apish"
    rate_limit_key: ClassVar[str] = "apish.copilot"
    requests_per_minute: ClassVar[int] = 30
    base_url: ClassVar[str] = "https://api.api.sh/copilot/v1/ask"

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
        self._api_key = self._settings.require("apish_api_key")
        timeout = max(float(self._settings.default_timeout_s), _MIN_TIMEOUT_S)
        self._http = json_client(timeout_s=timeout, transport=self._transport)

    def ask(self, prompt: str) -> EngineAnswer:
        """Run `prompt` through Copilot Search and normalise the answer."""
        if self._http is None or self._api_key is None:
            self.authenticate()
        assert self._http is not None  # noqa: S101 - narrowed by authenticate()
        started = time.perf_counter()
        payload = self.call(
            "copilot_ask",
            lambda: self._get(prompt),
            estimated_cost_usd=self._settings.cost_copilot_call_usd,
        )
        self.note_usage(
            model=str(payload.get("model") or "copilot"),
            search_calls=1,
            modelled_cost_usd=self._settings.cost_copilot_call_usd,
        )
        answer = parse_copilot(prompt, payload)
        answer.latency_ms = (time.perf_counter() - started) * 1000.0
        _logger.info(
            "copilot_answer",
            extra={
                "web_triggered": answer.web_triggered,
                "citations": len(answer.citations),
                "cached": bool(payload.get("cached")),
            },
        )
        return answer

    # -- internals ---------------------------------------------------------

    def _get(self, prompt: str) -> dict[str, Any]:
        """One GET against api.sh with status and JSON checks."""
        assert self._http is not None  # noqa: S101 - callers authenticate first
        params = {
            "prompt": prompt[:_MAX_PROMPT_CHARS],
            "country": self._locale.country.upper(),
            # A cached second answer is not a second observation.
            "fresh": "1",
        }
        response = self._http.get(
            self.base_url, params=params, headers={"x-api-key": self._api_key or ""}
        )
        check_response(self.service_name, response)
        return parse_json(self.service_name, response)


def parse_copilot(prompt: str, payload: dict[str, Any]) -> EngineAnswer:
    """Normalise an api.sh Copilot payload into an `EngineAnswer`. Pure."""
    text = str(payload.get("answer_text") or payload.get("answer_markdown") or "")
    citations: list[Citation] = []
    snippets: list[SourceSnippet] = []
    seen: set[str] = set()
    for entry in payload.get("citations") or []:
        if not isinstance(entry, dict):
            continue
        url = str(entry.get("url") or "").strip()
        domain = registrable_domain(url)
        if not url or not domain or url in seen:
            continue
        seen.add(url)
        title = str(entry.get("title") or "").strip() or None
        citations.append(Citation(url=url, domain=domain, title=title, position=len(citations) + 1))
        snippet = str(entry.get("snippet") or "").strip()
        if snippet:
            snippets.append(SourceSnippet(url=url, snippet=snippet[:1000], title=title))
    return EngineAnswer(
        engine=Engine.COPILOT,
        model=str(payload.get("model") or "copilot"),
        prompt=prompt,
        answer_text=text,
        # Copilot Search always searches; an answer with sources is the trigger.
        web_triggered=bool(text or citations),
        citations=citations,
        source_snippets=snippets,
    )
