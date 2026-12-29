"""The two enrichment passes: search volume for prompts, traffic for cited domains (ADR 0034).

Both passes are the same shape and obey the same three rules:

* **A hard cap in vendor units.** The pass checks the cap before every lookup
  and stops before the one that could pass it. A lookup bills ten units when
  Semrush has a row and nothing when it does not, so the stated worst case
  (`wanted` x 10) is an upper bound, never an estimate that can be exceeded.
* **Nothing is asked twice inside the TTL.** A stored answer, including "no
  data", is reused until it is older than `SEMRUSH_ENRICHMENT_TTL_DAYS`.
* **A failure is not an answer.** A lookup that errors is not stored, and three
  failures in a row end the pass: a wrong key or an outage should cost three
  requests, not three hundred.

Neither function decides to spend. They are called by `scripts/enrich.py`
after an owner has passed `--approve-spend`; no route and no scheduler calls
them.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Final, Protocol

from src.core.errors import IntegrationError, UpstreamClientError
from src.core.logger import get_logger
from src.integrations.schemas import DomainRecord, KeywordRecord
from src.modules.enrichment.keywords import candidates
from src.modules.enrichment.schemas import (
    DomainTraffic,
    KeywordVolume,
    LookupOutcome,
    PassSummary,
    PromptRef,
)
from src.modules.enrichment.store import EnrichmentStore

__all__ = [
    "UNITS_PER_LOOKUP",
    "VendorLookups",
    "enrich_traffic",
    "enrich_volumes",
    "semrush_database",
    "traffic_lookups",
    "volume_lookups",
]

_logger = get_logger("enrichment.service")

UNITS_PER_LOOKUP: Final = 10
"""Semrush's price for one returned row of either report."""
_MAX_CONSECUTIVE_ERRORS: Final = 3
# Semrush is not ISO 3166 everywhere: the United Kingdom's database is `uk`.
_DATABASE_FOR_COUNTRY: Final = {"gb": "uk"}
_KEY_LIKE: Final = re.compile(r"\b[0-9a-fA-F]{24,}\b")
# What one lookup may fail with and the pass survive. A missing key or a tripped
# guardrail is not in the list: those are for the owner, not for a retry.
_LOOKUP_FAILED: Final = (IntegrationError, UpstreamClientError)

Progress = Callable[[int, int], None]


class VendorLookups(Protocol):
    """The part of `SemrushClient` a pass uses; a test hands in a scripted one."""

    @property
    def units_consumed(self) -> int:
        """Units billed by this client so far."""
        ...

    def phrase_all(self, phrase: str, *, database: str | None = None) -> KeywordRecord | None:
        """Volume for `phrase`, or None when the vendor has none."""
        ...

    def domain_rank(self, domain: str, *, database: str | None = None) -> DomainRecord | None:
        """Organic totals for `domain`, or None when the vendor has none."""
        ...


def semrush_database(country: str | None, default: str) -> str:
    """The regional database for a project's market.

    Args:
        country: The project locale's ISO 3166-1 alpha-2 code, if it has one.
        default: `SEMRUSH_DATABASE`, used when the project has no locale.
    """
    code = (country or "").strip().lower()
    return _DATABASE_FOR_COUNTRY.get(code, code) or default.strip().lower()


def _in_date(fetched_at: datetime, now: datetime, ttl_days: int) -> bool:
    stamp = fetched_at if fetched_at.tzinfo else fetched_at.replace(tzinfo=UTC)
    return now - stamp < timedelta(days=ttl_days)


def _needs_lookup(prompt: PromptRef, mapped: str | None) -> bool:
    """A prompt the pipeline already gave a volume needs nothing, unless re-mapped."""
    return mapped is not None or prompt.stored_volume <= 0


def volume_lookups(
    prompts: Sequence[PromptRef],
    keyword_map: Mapping[str, str],
    volumes: Mapping[str, KeywordVolume],
    *,
    now: datetime,
    ttl_days: int,
) -> list[str]:
    """Distinct phrases a pass could still have to ask about, worst case, in asking order.

    Worst case because a prompt's core keyword is asked only when its own text
    turns out to have no volume, and that is not known until it has been asked.
    """
    wanted: dict[str, None] = {}
    for prompt in prompts:
        mapped = keyword_map.get(prompt.prompt_id)
        if not _needs_lookup(prompt, mapped):
            continue
        for phrase, _source in candidates(prompt, mapped):
            row = volumes.get(phrase)
            if row is None or not _in_date(row.fetched_at, now, ttl_days):
                wanted.setdefault(phrase)
            elif row.status is LookupOutcome.OK and row.search_volume > 0:
                break
    return list(wanted)


def traffic_lookups(
    domains: Sequence[str],
    traffic: Mapping[str, DomainTraffic],
    *,
    now: datetime,
    ttl_days: int,
) -> list[str]:
    """Distinct domains with no stored figure in date, in the order given."""
    wanted: dict[str, None] = {}
    for raw in domains:
        domain = raw.strip().lower()
        row = traffic.get(domain)
        if domain and (row is None or not _in_date(row.fetched_at, now, ttl_days)):
            wanted.setdefault(domain)
    return list(wanted)


def _describe(exc: Exception) -> str:
    """An error in one line, with anything shaped like a key removed."""
    return _KEY_LIKE.sub("[redacted]", f"{type(exc).__name__}: {exc}")[:200]


class _Budget:
    """Units billed since the pass began, against its cap."""

    def __init__(self, client: VendorLookups, max_units: int) -> None:
        self._client = client
        self._start = client.units_consumed
        self.max_units = max(0, max_units)

    @property
    def spent(self) -> int:
        return self._client.units_consumed - self._start

    def allows_one_more(self) -> bool:
        return self.spent + UNITS_PER_LOOKUP <= self.max_units


def enrich_volumes(
    store: EnrichmentStore,
    client: VendorLookups,
    prompts: Sequence[PromptRef],
    *,
    database: str,
    max_units: int,
    ttl_days: int,
    now: datetime | None = None,
    progress: Progress | None = None,
) -> PassSummary:
    """Look up search volume for the prompts that have none on file.

    Args:
        store: Where lookups are kept.
        client: The vendor connector.
        prompts: The project's prompts.
        database: Semrush regional database for the project's market.
        max_units: Hard cap on units this pass may bill.
        ttl_days: Age below which a stored answer is reused.
        now: Clock override for tests.
        progress: Called with (lookups made, lookups wanted) after each lookup.
    """
    moment = now or datetime.now(UTC)
    mapping = {
        pid: r.keyword for pid, r in store.keyword_map([p.prompt_id for p in prompts]).items()
    }
    phrases = sorted({ph for p in prompts for ph, _ in candidates(p, mapping.get(p.prompt_id))})
    volumes = store.volumes(database, phrases)
    wanted = volume_lookups(prompts, mapping, volumes, now=moment, ttl_days=ttl_days)
    summary = PassSummary(
        kind="volumes", database=database, wanted=len(wanted), max_units=max_units
    )
    budget = _Budget(client, max_units)
    failed: set[str] = set()
    reused: set[str] = set()
    streak = 0

    for prompt in prompts:
        mapped = mapping.get(prompt.prompt_id)
        if summary.stopped or not _needs_lookup(prompt, mapped):
            continue
        for phrase, _source in candidates(prompt, mapped):
            row = volumes.get(phrase)
            if row is not None and _in_date(row.fetched_at, moment, ttl_days):
                reused.add(phrase)
                if row.status is LookupOutcome.OK and row.search_volume > 0:
                    break
                continue
            if phrase in failed:
                break
            if not budget.allows_one_more():
                summary.stopped = "budget"
                break
            try:
                record = client.phrase_all(phrase, database=database)
            except _LOOKUP_FAILED as exc:
                failed.add(phrase)
                streak += 1
                summary.errors += 1
                summary.last_error = _describe(exc)
                _logger.warning("volume_lookup_failed", extra={"error": summary.last_error})
                if streak >= _MAX_CONSECUTIVE_ERRORS:
                    summary.stopped = "errors"
                # The prompt's own text is unknown, so its seed may not stand in.
                break
            streak = 0
            found = record is not None and record.search_volume > 0
            saved = KeywordVolume(
                keyword=phrase,
                database=database,
                status=LookupOutcome.OK if found else LookupOutcome.NO_DATA,
                search_volume=record.search_volume if record else 0,
                cpc=record.cpc if record else 0.0,
                competition=record.competition if record else 0.0,
                fetched_at=moment,
            )
            store.save_volume(saved)
            volumes[phrase] = saved
            summary.looked_up += 1
            summary.found += int(found)
            summary.no_data += int(not found)
            if progress:
                progress(summary.looked_up, summary.wanted)
            if found:
                break

    summary.reused = len(reused)
    summary.units = budget.spent
    summary.remaining = len(
        volume_lookups(prompts, mapping, volumes, now=moment, ttl_days=ttl_days)
    )
    return summary


def enrich_traffic(
    store: EnrichmentStore,
    client: VendorLookups,
    domains: Sequence[str],
    *,
    database: str,
    max_units: int,
    ttl_days: int,
    now: datetime | None = None,
    progress: Progress | None = None,
) -> PassSummary:
    """Look up organic traffic for the cited domains that have none on file.

    Args:
        store: Where lookups are kept.
        client: The vendor connector.
        domains: Registrable domains, most important first; the cap cuts the tail.
        database: Semrush regional database for the project's market.
        max_units: Hard cap on units this pass may bill.
        ttl_days: Age below which a stored answer is reused.
        now: Clock override for tests.
        progress: Called with (lookups made, lookups wanted) after each lookup.
    """
    moment = now or datetime.now(UTC)
    asked = list(dict.fromkeys(d.strip().lower() for d in domains if d.strip()))
    traffic = store.traffic(database, asked)
    wanted = traffic_lookups(asked, traffic, now=moment, ttl_days=ttl_days)
    summary = PassSummary(
        kind="traffic",
        database=database,
        wanted=len(wanted),
        max_units=max_units,
        reused=len(asked) - len(wanted),
    )
    budget = _Budget(client, max_units)
    streak = 0

    for domain in wanted:
        if not budget.allows_one_more():
            summary.stopped = "budget"
            break
        try:
            record = client.domain_rank(domain, database=database)
        except _LOOKUP_FAILED as exc:
            streak += 1
            summary.errors += 1
            summary.last_error = _describe(exc)
            _logger.warning("traffic_lookup_failed", extra={"error": summary.last_error})
            if streak >= _MAX_CONSECUTIVE_ERRORS:
                summary.stopped = "errors"
                break
            continue
        streak = 0
        saved = DomainTraffic(
            domain=domain,
            database=database,
            status=LookupOutcome.OK if record else LookupOutcome.NO_DATA,
            organic_traffic=record.organic_traffic if record else 0,
            organic_keywords=record.organic_keywords if record else 0,
            rank=record.rank if record else 0,
            fetched_at=moment,
        )
        store.save_traffic(saved)
        traffic[domain] = saved
        summary.looked_up += 1
        summary.found += int(record is not None)
        summary.no_data += int(record is None)
        if progress:
            progress(summary.looked_up, summary.wanted)

    summary.units = budget.spent
    summary.remaining = len(traffic_lookups(asked, traffic, now=moment, ttl_days=ttl_days))
    return summary
