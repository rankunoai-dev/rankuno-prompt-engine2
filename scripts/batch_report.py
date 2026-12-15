"""Daily spend and platform-health report over the usage ledger.

Answers three questions from stored data only, calling no vendor and costing
nothing:

1. What has been spent - today, over a window, by vendor, engine, source and
   day - and how close that is to the configured ceilings.
2. How each platform is behaving - success rate, why calls failed, latency,
   cost per successful call, and the share of samples that failed.
3. What a batch of N prompts would cost and how long it would take, projected
   from the per-call costs this ledger has actually observed rather than from
   the configured estimates alone.

Seeded demonstration rows are excluded by default: they were written by
`seed_demo_project.py` without calling a vendor, so counting them would
overstate spend by an order of magnitude. `--include-demo` puts them back.

Usage (from the repository root, with the venv python):
    python scripts/batch_report.py
    python scripts/batch_report.py --days 7
    python scripts/batch_report.py --forecast 8000 --samples 2
    python scripts/batch_report.py --json
    python scripts/batch_report.py --db /data/prompt_tracker.sqlite

For the live deployment, either point `--db` at a copy of the Railway volume's
database, or read spend alone straight from the running control plane, which
needs no code here:

    curl -u "$CONTROL_PLANE_USER:$CONTROL_PLANE_PASSWORD" \
        "https://<host>/api/costs?days=1"
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

DEFAULT_DB = REPO_ROOT / "data" / "prompt_tracker.sqlite"

#: Cost actually charged for a call: what the vendor reported, else what the
#: list-price model computed, else the configured estimate. Mirrors the order
#: `src/modules/prompt_tracking/costing.py` uses.
COST_SQL = "coalesce(vendor_cost_usd, modelled_cost_usd, estimated_cost_usd, 0)"

#: Engines whose samples the pipeline buys. Everything else in the ledger
#: (Semrush harvest, keyword rank, redirect resolution, bot ranges, alerts)
#: is shared across a run rather than attributable to one prompt x platform.
SAMPLE_ENGINES = ("GOOGLE_AI_OVERVIEW", "CHATGPT_SEARCH", "PERPLEXITY", "GEMINI")


def build_parser() -> argparse.ArgumentParser:
    """Command-line arguments."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="tracker SQLite file")
    parser.add_argument(
        "--days", type=int, default=1, help="window in days (default 1 = today UTC)"
    )
    parser.add_argument("--forecast", type=int, default=8000, help="batch size to project")
    parser.add_argument(
        "--samples",
        type=int,
        default=2,
        help="samples per engine assumed in the projection (adaptive sampling floor is 2)",
    )
    parser.add_argument(
        "--workers", type=int, default=4, help="PIPELINE_MAX_WORKERS for the wall-clock estimate"
    )
    parser.add_argument(
        "--include-demo", action="store_true", help="count seeded demonstration rows"
    )
    parser.add_argument(
        "--json", action="store_true", dest="as_json", help="machine-readable output"
    )
    return parser


def _rows(
    conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()
) -> list[tuple[Any, ...]]:
    """Run a read-only query."""
    return list(conn.execute(sql, params))


def _pct(part: float, whole: float) -> float:
    """Percentage, zero when there is nothing to divide."""
    return round(100.0 * part / whole, 1) if whole else 0.0


def _quantile(values: list[float], q: float) -> float:
    """Nearest-rank quantile; good enough for latency reporting."""
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(q * len(ordered)))
    return round(ordered[index] / 1000.0, 2)


def _demo_clause(include_demo: bool) -> str:
    """SQL fragment excluding seeded rows unless asked to keep them."""
    return "" if include_demo else " and source != 'demo'"


def collect(conn: sqlite3.Connection, days: int, include_demo: bool) -> dict[str, Any]:
    """Everything the report needs, in one pass over the ledger."""
    since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    demo = _demo_clause(include_demo)

    spend_today = _rows(
        conn,
        f"select count(*), round(sum({COST_SQL}), 4) from api_calls "  # noqa: S608 - fragment is a literal
        f"where substr(ts, 1, 10) = ?{demo}",
        (today,),
    )[0]
    spend_window = _rows(
        conn,
        f"select count(*), round(sum({COST_SQL}), 4) from api_calls where ts >= ?{demo}",  # noqa: S608
        (since,),
    )[0]
    all_time = _rows(
        conn,
        f"select count(*), round(sum({COST_SQL}), 4) from api_calls where 1=1{demo}",  # noqa: S608
    )[0]

    by_vendor = _rows(
        conn,
        f"select vendor, status, count(*), round(sum({COST_SQL}), 4), "  # noqa: S608
        f"round(avg({COST_SQL}), 5), avg(latency_ms) from api_calls where ts >= ?{demo} "
        "group by vendor, status order by vendor, status",
        (since,),
    )
    by_day = _rows(
        conn,
        f"select substr(ts, 1, 10) d, count(*), round(sum({COST_SQL}), 4) from api_calls "  # noqa: S608
        f"where ts >= ?{demo} group by d order by d",
        (since,),
    )
    by_source = _rows(
        conn,
        f"select source, count(*), round(sum({COST_SQL}), 4) from api_calls where ts >= ?{demo} "  # noqa: S608
        "group by source order by 3 desc",
        (since,),
    )
    errors = _rows(
        conn,
        f"select vendor, coalesce(engine, '-'), substr(coalesce(error, ''), 1, 80), count(*) "  # noqa: S608
        f"from api_calls where status != 'ok' and ts >= ?{demo} group by 1, 2, 3 order by 4 desc",
        (since,),
    )
    demo_run_ids = {
        r[0]
        for r in _rows(
            conn,
            "select distinct run_id from api_calls where source = 'demo' and run_id is not null",
        )
    }
    runs = [
        r
        for r in _rows(
            conn,
            "select run_id, lob, started_at, finished_at, prompts_selected, engine_calls, "
            "failed_engine_calls, round(estimated_cost_usd, 4) from runs where started_at >= ? "
            "order by started_at desc limit 60",
            (since,),
        )
        if include_demo or r[0] not in demo_run_ids
    ][:25]

    # Per-engine call behaviour, all time: the window is usually too small to
    # say anything about reliability, and reliability is what this is for.
    engines: dict[str, dict[str, Any]] = {}
    for engine in SAMPLE_ENGINES:
        calls = _rows(
            conn,
            f"select status, count(*), round(sum({COST_SQL}), 4), round(avg({COST_SQL}), 5) "  # noqa: S608
            f"from api_calls where engine = ?{demo} group by status",
            (engine,),
        )
        latencies = [
            float(r[0])
            for r in _rows(
                conn,
                f"select latency_ms from api_calls where engine = ? and status = 'ok' "  # noqa: S608
                f"and latency_ms is not null and latency_ms > 0{demo}",
                (engine,),
            )
        ]
        ok = sum(r[1] for r in calls if r[0] == "ok")
        bad = sum(r[1] for r in calls if r[0] != "ok")
        cost = sum(r[2] or 0.0 for r in calls)
        engines[engine] = {
            "calls_ok": ok,
            "calls_failed": bad,
            "error_pct": _pct(bad, ok + bad),
            "usd": round(cost, 4),
            "usd_per_ok_call": round(cost / ok, 5) if ok else None,
            "latency_p50_s": _quantile(latencies, 0.5),
            "latency_p95_s": _quantile(latencies, 0.95),
        }

    # Sample-level health from the snapshots, which is where a failed call is
    # visible: a failure writes a snapshot row and no sample row.
    demo_runs = demo_run_ids
    snap_sql = (
        "select engine, count(*), sum(samples), sum(failed_samples), "
        "avg(client_citation_rate), avg(mention_rate), run_id "
        "from snapshots group by engine, run_id"
    )
    agg: dict[str, dict[str, float]] = {}
    for engine, pairs, samples, failed, cite, mention, run_id in _rows(conn, snap_sql):
        if not include_demo and run_id in demo_runs:
            continue
        bucket = agg.setdefault(
            engine, {"pairs": 0, "samples": 0, "failed": 0, "cite": 0.0, "mention": 0.0, "n": 0}
        )
        bucket["pairs"] += pairs or 0
        bucket["samples"] += samples or 0
        bucket["failed"] += failed or 0
        bucket["cite"] += (cite or 0.0) * (pairs or 0)
        bucket["mention"] += (mention or 0.0) * (pairs or 0)
        bucket["n"] += pairs or 0
    for engine, bucket in agg.items():
        node = engines.setdefault(engine, {})
        node["pairs"] = int(bucket["pairs"])
        node["samples"] = int(bucket["samples"])
        node["samples_failed"] = int(bucket["failed"])
        node["sample_fail_pct"] = _pct(bucket["failed"], bucket["samples"])
        node["citation_rate_pct"] = (
            round(100.0 * bucket["cite"] / bucket["n"], 1) if bucket["n"] else 0.0
        )
        node["mention_rate_pct"] = (
            round(100.0 * bucket["mention"] / bucket["n"], 1) if bucket["n"] else 0.0
        )

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "window_days": days,
        "spend": {
            "today_calls": spend_today[0],
            "today_usd": spend_today[1] or 0.0,
            "window_calls": spend_window[0],
            "window_usd": spend_window[1] or 0.0,
            "all_time_calls": all_time[0],
            "all_time_usd": all_time[1] or 0.0,
        },
        "by_vendor": by_vendor,
        "by_day": by_day,
        "by_source": by_source,
        "errors": errors,
        "runs": runs,
        "engines": engines,
    }


def forecast(data: dict[str, Any], prompts: int, samples: int, workers: int) -> dict[str, Any]:
    """Project a batch from the per-call costs and latencies actually observed."""
    per_prompt_usd = 0.0
    per_prompt_seconds = 0.0
    lines = []
    for engine in SAMPLE_ENGINES:
        node = data["engines"].get(engine, {})
        unit = node.get("usd_per_ok_call")
        latency = node.get("latency_p50_s") or 0.0
        if unit is None:
            lines.append(
                {"engine": engine, "usd_per_call": None, "note": "no successful call in the ledger"}
            )
            continue
        per_prompt_usd += unit * samples
        per_prompt_seconds += latency * samples
        lines.append({"engine": engine, "usd_per_call": unit, "latency_p50_s": latency})
    calls = prompts * len(SAMPLE_ENGINES) * samples
    wall_hours = round(prompts * per_prompt_seconds / max(workers, 1) / 3600.0, 1)
    return {
        "prompts": prompts,
        "samples_per_engine": samples,
        "engine_calls": calls,
        "usd_per_prompt": round(per_prompt_usd, 4),
        "usd_total": round(per_prompt_usd * prompts, 2),
        "wall_clock_hours": wall_hours,
        "workers": workers,
        "per_engine": lines,
    }


def _flag_discrepancies(data: dict[str, Any]) -> list[str]:
    """Platform problems worth a human's attention, with the reason attached."""
    out = []
    for engine in SAMPLE_ENGINES:
        node = data["engines"].get(engine)
        if not node:
            continue
        fail = node.get("sample_fail_pct", 0.0)
        err = node.get("error_pct", 0.0)
        if fail >= 50.0:
            out.append(
                f"{engine}: {fail}% of samples failed - every figure shown for it "
                "rests on the remainder."
            )
        elif fail >= 10.0:
            out.append(f"{engine}: {fail}% of samples failed, enough to bias its rates downward.")
        if err >= 10.0 and fail < 50.0:
            out.append(f"{engine}: {err}% of calls errored at the vendor.")
        cite = node.get("citation_rate_pct")
        mention = node.get("mention_rate_pct")
        if (
            cite is not None
            and mention is not None
            and mention >= 30.0
            and cite <= 2.0
            and node.get("samples")
        ):
            out.append(
                f"{engine}: named in {mention}% of answers but cited in {cite}% - "
                "mentions are not converting to links, which is a content "
                "problem, not a tracking fault."
            )
    return out


def render(data: dict[str, Any], projection: dict[str, Any]) -> str:
    """The human-readable report."""
    lines: list[str] = []
    add = lines.append
    spend = data["spend"]

    add("=" * 78)
    add("SPEND")
    add("=" * 78)
    add(f"  today (UTC)      {spend['today_calls']:>6} calls   ${spend['today_usd']:.4f}")
    add(
        f"  last {data['window_days']:>2} day(s)   {spend['window_calls']:>6} calls"
        f"   ${spend['window_usd']:.4f}"
    )
    add(f"  all time         {spend['all_time_calls']:>6} calls   ${spend['all_time_usd']:.4f}")

    if data["by_day"]:
        add("")
        add("  per day")
        for day, n, usd in data["by_day"]:
            add(f"    {day}   {n:>5} calls   ${usd or 0:.4f}")

    if data["by_vendor"]:
        add("")
        add("  per vendor (window)")
        add(f"    {'vendor':<16}{'status':<8}{'calls':>7}{'usd':>11}{'per call':>11}{'avg s':>8}")
        for vendor, status, n, usd, per, lat in data["by_vendor"]:
            secs = round((lat or 0) / 1000.0, 1)
            add(f"    {vendor:<16}{status:<8}{n:>7}{usd or 0:>11.4f}{per or 0:>11.5f}{secs:>8.1f}")

    if data["by_source"]:
        add("")
        add("  per source (window)")
        for source, n, usd in data["by_source"]:
            add(f"    {source:<16}{n:>6} calls   ${usd or 0:.4f}")

    add("")
    add("=" * 78)
    add("BATCH / RUNS")
    add("=" * 78)
    if data["runs"]:
        add(f"  {'started':<22}{'lob':<26}{'prompts':>8}{'calls':>7}{'failed':>8}{'usd':>9}")
        for _rid, lob, started, _fin, prompts, calls, failed, usd in data["runs"]:
            add(
                f"  {str(started)[:19]:<22}{str(lob)[:25]:<26}{prompts or 0:>8}"
                f"{calls or 0:>7}{failed or 0:>8}{usd or 0:>9.4f}"
            )
    else:
        add("  no runs started in the window.")

    add("")
    add("=" * 78)
    add("PLATFORM HEALTH  (all time; a day's window is too small to judge reliability)")
    add("=" * 78)
    add(
        f"  {'engine':<22}{'ok':>6}{'err':>6}{'err%':>7}{'smpl':>7}{'fail%':>7}"
        f"{'cite%':>7}{'ment%':>7}{'$/ok':>9}{'p50s':>7}"
    )
    for engine in SAMPLE_ENGINES:
        node = data["engines"].get(engine, {})
        per = node.get("usd_per_ok_call")
        add(
            f"  {engine:<22}{node.get('calls_ok', 0):>6}{node.get('calls_failed', 0):>6}"
            f"{node.get('error_pct', 0):>7.1f}{node.get('samples', 0):>7}"
            f"{node.get('sample_fail_pct', 0):>7.1f}{node.get('citation_rate_pct', 0):>7.1f}"
            f"{node.get('mention_rate_pct', 0):>7.1f}"
            f"{(f'{per:.5f}' if per is not None else '-'):>9}{node.get('latency_p50_s', 0):>7.2f}"
        )

    if data["errors"]:
        add("")
        add("  why calls failed (window)")
        for vendor, engine, err, n in data["errors"]:
            add(f"    {n:>3}x  {vendor}/{engine}: {err}")

    flags = _flag_discrepancies(data)
    add("")
    add("=" * 78)
    add("DISCREPANCIES")
    add("=" * 78)
    if flags:
        for flag in flags:
            add(f"  ! {flag}")
    else:
        add("  none: no platform is failing or under-converting beyond the thresholds.")

    add("")
    add("=" * 78)
    add(
        f"PROJECTION - {projection['prompts']} prompts x {len(SAMPLE_ENGINES)} platforms "
        f"x {projection['samples_per_engine']} samples"
    )
    add("=" * 78)
    for line in projection["per_engine"]:
        if line["usd_per_call"] is None:
            add(f"  {line['engine']:<22} {line['note']}")
        else:
            add(
                f"  {line['engine']:<22} ${line['usd_per_call']:.5f}/call"
                f"   p50 {line['latency_p50_s']:.2f}s"
            )
    add("")
    add(f"  engine calls      {projection['engine_calls']:,}")
    add(f"  cost per prompt   ${projection['usd_per_prompt']:.4f}")
    add(f"  cost of the batch ${projection['usd_total']:,.2f}")
    add(
        f"  wall clock        ~{projection['wall_clock_hours']} h"
        f" at {projection['workers']} workers"
    )
    add("")
    add("  $/ok is total spend on that engine divided by its successful calls, so money")
    add("  burnt on failures is carried into the unit cost. That is the number to budget")
    add("  with.")
    add("")
    add("  Excludes the once-per-run costs (Semrush harvest, one keyword-rank call per")
    add("  distinct seed keyword, redirect resolution, sentiment judging, the report")
    add("  narrative) and assumes no snapshot reuse and no adaptive early stop.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Entry point."""
    args = build_parser().parse_args(argv)
    if not args.db.exists():
        sys.stderr.write(f"no database at {args.db}\n")
        return 2
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    try:
        data = collect(conn, args.days, args.include_demo)
    finally:
        conn.close()
    projection = forecast(data, args.forecast, args.samples, args.workers)
    if args.as_json:
        sys.stdout.write(
            json.dumps({"report": data, "projection": projection}, indent=2, default=str) + "\n"
        )
    else:
        sys.stdout.write(render(data, projection) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
