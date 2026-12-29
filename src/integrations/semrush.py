"""Semrush Analytics API v3 connector — keyword demand and domain traffic.

Semrush is the *only* source of search-volume grounding in the pipeline, and it
bills per returned row. Two properties of the API shape this connector:

* Every call sends `display_limit` explicitly. Unset, Semrush returns up to
  10,000 rows and bills for all of them.
* Errors arrive as HTTP 200 with a text body such as `ERROR 50 :: NOTHING FOUND`.
  Treating "200 OK" as success — which the Phase 1 validation did — would parse
  an error message as a keyword.

Unit accounting is enforced per run via `SEMRUSH_MAX_UNITS_PER_RUN`. Published
rates (units per row) are declared next to each report so a reviewer can check
them against the vendor's price list in one glance.

Every report takes an optional `database`. The pipeline's seed research uses
the configured one; enrichment of a project's own prompts and cited domains
passes the project's market, because a Canadian project read against the US
database gets US demand under a Canadian label (ADR 0034).
"""

from __future__ import annotations

import csv
from typing import ClassVar, Final

import httpx

from src.core.config import Settings
from src.core.errors import IntegrationError, UpstreamClientError
from src.core.logger import get_logger
from src.integrations.base_client import BaseAPIClient
from src.integrations.http import check_response, json_client
from src.integrations.schemas import DomainRecord, KeywordRecord, KeywordSource

__all__ = ["SemrushClient"]

_logger = get_logger("integrations.semrush")

# Units billed per returned row, per Semrush's Analytics API price list.
_UNITS_PER_ROW: Final[dict[KeywordSource, int]] = {
    KeywordSource.PHRASE_QUESTIONS: 40,
    KeywordSource.PHRASE_ALL: 10,
    KeywordSource.PHRASE_RELATED: 40,
}
_REPORT_TYPE: Final[dict[KeywordSource, str]] = {
    KeywordSource.PHRASE_QUESTIONS: "phrase_questions",
    KeywordSource.PHRASE_ALL: "phrase_all",
    KeywordSource.PHRASE_RELATED: "phrase_related",
}
_EXPORT_COLUMNS = "Ph,Nq,Cp,Co,Nr"
# Domain Overview (one database): 10 units per line, one line per call.
_DOMAIN_RANK: Final = "domain_rank"
_DOMAIN_RANK_UNITS: Final = 10
_DOMAIN_COLUMNS: Final = "Dn,Rk,Or,Ot"
_NOTHING_FOUND = "ERROR 50 :: NOTHING FOUND"


class SemrushClient(BaseAPIClient):
    """Keyword-report connector for the Semrush Analytics API v3."""

    service_name: ClassVar[str] = "semrush"
    rate_limit_key: ClassVar[str] = "semrush.api"
    requests_per_minute: ClassVar[int] = 60
    base_url: ClassVar[str] = "https://api.semrush.com/"

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        """Build a client.

        Args:
            settings: Configuration override, primarily for tests.
            transport: httpx transport override so tests never touch the network.
        """
        super().__init__(settings)
        self._api_key: str | None = None
        self._units_consumed = 0
        self._http = json_client(self._settings.default_timeout_s, transport=transport)

    @property
    def units_consumed(self) -> int:
        """Semrush API units billed by this client instance so far."""
        return self._units_consumed

    def authenticate(self) -> None:
        """Load the API key. Fails with an actionable message when unset."""
        self._api_key = self._settings.require("semrush_api_key").strip()

    def estimate_units(self, source: KeywordSource, rows: int) -> int:
        """Units a report of `rows` lines will bill."""
        return _UNITS_PER_ROW[source] * rows

    def phrase_questions(
        self, phrase: str, *, display_limit: int | None = None
    ) -> list[KeywordRecord]:
        """Question-form queries containing `phrase`, with volume and CPC."""
        return self._keyword_report(KeywordSource.PHRASE_QUESTIONS, phrase, display_limit)

    def phrase_all(self, phrase: str, *, database: str | None = None) -> KeywordRecord | None:
        """Volume, CPC and competition for `phrase` itself, or None if unknown.

        Args:
            phrase: The keyword, exactly as it should be looked up.
            database: Regional database, e.g. `ca`. Defaults to `SEMRUSH_DATABASE`.
        """
        rows = self._keyword_report(KeywordSource.PHRASE_ALL, phrase, 1, database=database)
        return rows[0] if rows else None

    def domain_rank(self, domain: str, *, database: str | None = None) -> DomainRecord | None:
        """Organic traffic, organic keywords and Semrush Rank of `domain`, or None if unknown.

        One line, ten units, and nothing when Semrush has no data for the
        domain in that database.

        Args:
            domain: A bare registrable domain, e.g. `example.com`.
            database: Regional database. Defaults to `SEMRUSH_DATABASE`.

        Raises:
            IntegrationError: The call would pass `SEMRUSH_MAX_UNITS_PER_RUN`.
            UpstreamClientError: Semrush answered with an error, or with a row
                whose figures are not numbers.
        """
        target = domain.strip().lower()
        if not target:
            msg = "domain must not be empty."
            raise ValueError(msg)
        region = self._database(database)
        self._reserve(_DOMAIN_RANK, target, _DOMAIN_RANK_UNITS)
        params = {
            "type": _DOMAIN_RANK,
            "key": self._api_key,
            "domain": target,
            "database": region,
            "export_columns": _DOMAIN_COLUMNS,
        }
        body = self._fetch(_DOMAIN_RANK, params, _DOMAIN_RANK_UNITS)
        record = self._parse_domain(body, region)
        self._bill(_DOMAIN_RANK, rows=int(record is not None), units=_DOMAIN_RANK_UNITS)
        return record

    def phrase_related(
        self, phrase: str, *, display_limit: int | None = None
    ) -> list[KeywordRecord]:
        """Semantically related keywords for `phrase`."""
        return self._keyword_report(KeywordSource.PHRASE_RELATED, phrase, display_limit)

    # -- internals ---------------------------------------------------------

    def _database(self, database: str | None) -> str:
        """The regional database to ask, lower-cased; the configured one by default."""
        return (database or self._settings.semrush_database).strip().lower()

    def _reserve(self, report: str, subject: str, units: int) -> None:
        """Authenticate, and refuse a call that could pass the per-run unit ceiling."""
        if self._api_key is None:
            self.authenticate()
        projected = self._units_consumed + units
        ceiling = self._settings.semrush_max_units_per_run
        if projected > ceiling:
            raise IntegrationError(
                self.service_name,
                f"Refusing {report} for '{subject}': would reach {projected} units "
                f"against a per-run ceiling of {ceiling}.",
            )

    def _fetch(self, report: str, params: dict[str, str | None], worst_units: int) -> str:
        """One GET under the base client's protections; the ledger gets the worst case."""

        def request() -> str:
            response = self._http.get(self.base_url, params=params)
            check_response(self.service_name, response)
            return response.text

        return self.call(
            report,
            request,
            estimated_cost_usd=worst_units * self._settings.cost_semrush_unit_usd,
        )

    def _bill(self, report: str, *, rows: int, units: int) -> None:
        """Record what the returned rows cost. Semrush bills rows, not requests."""
        billed = units * rows
        self._units_consumed += billed
        self.note_usage(
            units=billed,
            modelled_cost_usd=round(billed * self._settings.cost_semrush_unit_usd, 6),
        )
        _logger.info("semrush_report", extra={"report": report, "rows": rows, "units": billed})

    def _keyword_report(
        self,
        source: KeywordSource,
        phrase: str,
        display_limit: int | None,
        *,
        database: str | None = None,
    ) -> list[KeywordRecord]:
        """Run one keyword report under the unit budget and parse its CSV."""
        limit = self._settings.semrush_display_limit if display_limit is None else display_limit
        if limit < 1:
            msg = "display_limit must be at least 1."
            raise ValueError(msg)
        region = self._database(database)
        report = _REPORT_TYPE[source]
        self._reserve(report, phrase, self.estimate_units(source, limit))
        params = {
            "type": report,
            "key": self._api_key,
            "phrase": phrase,
            "database": region,
            "export_columns": _EXPORT_COLUMNS,
            "display_limit": str(limit),
        }
        body = self._fetch(report, params, self.estimate_units(source, limit))
        records = self._parse(source, body, region)
        self._bill(report, rows=len(records), units=_UNITS_PER_ROW[source])
        return records

    def _parse_domain(self, body: str, database: str) -> DomainRecord | None:
        """Turn a one-line Domain Overview (or an in-band error) into a record.

        The figures are checked, not coerced: a keyword row with a blank cell is
        a keyword nobody bid on, but a domain row whose traffic is not a number
        is a response this parser does not understand, and storing it as zero
        would put a wrong figure beside a client's source for a month.
        """
        text = body.strip()
        if not text or text.startswith(_NOTHING_FOUND):
            return None
        if text.startswith("ERROR"):
            raise UpstreamClientError(self.service_name, 200, text[:200])
        rows = [row for row in csv.reader(text.splitlines()[1:], delimiter=";") if row]
        if not rows:
            return None
        row = [cell.strip() for cell in rows[0]]
        if len(row) < 4 or not row[0] or not all(_is_number(cell) for cell in row[1:4]):
            raise UpstreamClientError(self.service_name, 200, f"unreadable row: {text[:160]}")
        return DomainRecord(
            domain=row[0].lower(),
            rank=_to_int(row[1]),
            organic_keywords=_to_int(row[2]),
            organic_traffic=_to_int(row[3]),
            database=database,
        )

    def _parse(self, source: KeywordSource, body: str, database: str) -> list[KeywordRecord]:
        """Turn Semrush's semicolon CSV (or in-band error) into records."""
        text = body.strip()
        if not text:
            return []
        if text.startswith("ERROR"):
            if text.startswith(_NOTHING_FOUND):
                return []
            raise UpstreamClientError(self.service_name, 200, text[:200])

        lines = text.splitlines()
        records: list[KeywordRecord] = []
        for row in csv.reader(lines[1:], delimiter=";"):
            if len(row) < 5 or not row[0].strip():
                continue
            records.append(
                KeywordRecord(
                    keyword=row[0].strip(),
                    search_volume=_to_int(row[1]),
                    cpc=_to_float(row[2]),
                    competition=min(1.0, _to_float(row[3])),
                    num_results=_to_int(row[4]),
                    database=database,
                    source=source,
                )
            )
        return records


def _is_number(raw: str) -> bool:
    """True for a non-negative numeric cell; a blank cell is not a number."""
    try:
        return float(raw.strip()) >= 0
    except ValueError:
        return False


def _to_int(raw: str) -> int:
    """Parse a Semrush numeric cell, treating blanks as zero."""
    try:
        return int(float(raw.strip() or 0))
    except ValueError:
        return 0


def _to_float(raw: str) -> float:
    """Parse a Semrush decimal cell, treating blanks as zero."""
    try:
        return float(raw.strip() or 0.0)
    except ValueError:
        return 0.0
