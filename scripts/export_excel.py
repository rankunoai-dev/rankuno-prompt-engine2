r"""Export captured runs as a client-ready Excel workbook, from the command line.

The workbook itself is built by `src/modules/reporting/workbook.py`, which the
app's Reports tab also calls (ADR 0029). This script is only the terminal door
onto it, deliberately: a sheet an analyst sends a client must not depend on
which of the two routes produced it.

Rates pool the answers in scope and never average the runs' percentages, and
every rate from two or more answers carries its 95% band. Up to two answers per
prompt x platform the sheet keeps the familiar First Run / Second Run columns;
past that the pair row carries the pooled figures and the answers move to an
`Answers` sheet.

Usage (from the repository root, with the venv python):
    python scripts/export_excel.py --lob "Insurance Canada" --market Canada \
        --brand Manulife --client-domain manulife.ca \
        --competitor "Sun Life" --competitor-domain sunlife.ca \
        --out reports/manulife-canada.xlsx

Pool several captures by repeating `--run-id`, or by date:
    python scripts/export_excel.py ... --date-from 2026-11-28 --date-to 2026-11-30
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import UTC, date, datetime, time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from src.modules.reporting.workbook import (  # noqa: E402
    WorkbookOptions,
    build_workbook,
    resolve_runs,
    workbook_csv,
    workbook_json,
)

DEFAULT_DB = REPO_ROOT / "data" / "prompt_tracker.sqlite"


def build_parser() -> argparse.ArgumentParser:
    """Command-line arguments."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--lob", required=True, help="Line of business the run was stored under.")
    parser.add_argument("--market", required=True, help="Sheet name, e.g. Canada.")
    parser.add_argument(
        "--run-id",
        action="append",
        default=[],
        help="Limit to these runs. Repeat to pool several captures of the same prompts.",
    )
    parser.add_argument(
        "--date-from", type=date.fromisoformat, default=None, help="YYYY-MM-DD, inclusive (UTC)."
    )
    parser.add_argument(
        "--date-to", type=date.fromisoformat, default=None, help="YYYY-MM-DD, inclusive (UTC)."
    )
    parser.add_argument("--brand", action="append", default=[], help="Brand term (repeatable).")
    parser.add_argument(
        "--client-domain", action="append", default=[], help="Brand domain (repeatable)."
    )
    parser.add_argument(
        "--competitor", action="append", default=[], help="Named competitor (repeatable)."
    )
    parser.add_argument(
        "--competitor-domain", action="append", default=[], help="Competitor domain (repeatable)."
    )
    parser.add_argument(
        "--media-domain", action="append", default=[], help="Extra media outlet domain."
    )
    parser.add_argument(
        "--project-id",
        default="",
        help="Join inbound crawler logs, which are stored per project. Without it the "
        "'pages read, never cited' column stays empty.",
    )
    parser.add_argument("--no-summary", action="store_true", help="Leave out the Summary sheet.")
    parser.add_argument(
        "--no-gap-analysis", action="store_true", help="Leave out the Gap Analysis sheet."
    )
    parser.add_argument(
        "--also",
        action="append",
        default=[],
        choices=["csv", "json"],
        help="Write a sibling file next to --out (repeatable).",
    )
    parser.add_argument(
        "--keep-identical",
        action="store_true",
        help="Keep byte-identical answers instead of collapsing them. Off by default: an "
        "identical answer is one observation however many times it was served.",
    )
    parser.add_argument("--out", type=Path, required=True)
    return parser


def _echo(percent: int, step: str) -> None:
    """Progress on stderr, so piping stdout still gives only the file paths."""
    sys.stderr.write(f"  {percent:>3}%  {step}\n")


def main(argv: list[str] | None = None) -> int:
    """Entry point."""
    args = build_parser().parse_args(argv)
    if not args.db.exists():
        sys.stderr.write(f"no database at {args.db}\n")
        return 2
    options = WorkbookOptions(
        project_id=args.project_id,
        market=args.market,
        brand_terms=tuple(args.brand),
        client_domains=tuple(d.lower().lstrip(".") for d in args.client_domain),
        competitor_names=tuple(args.competitor),
        competitor_domains=tuple(d.lower().lstrip(".") for d in args.competitor_domain),
        media_domains=tuple(args.media_domain),
        include_summary=not args.no_summary,
        include_gap_analysis=not args.no_gap_analysis,
        collapse_identical=not args.keep_identical,
    )
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    try:
        runs = resolve_runs(
            conn,
            args.lob,
            run_ids=args.run_id or None,
            date_from=(
                datetime.combine(args.date_from, time.min, tzinfo=UTC) if args.date_from else None
            ),
            date_to=datetime.combine(args.date_to, time.max, tzinfo=UTC) if args.date_to else None,
        )
        if not runs:
            sys.stderr.write(f"no runs match that selection for lob {args.lob!r}\n")
            return 1
        try:
            result = build_workbook(
                conn,
                args.lob,
                runs,
                options,
                on_progress=_echo,
            )
        except ValueError as error:
            sys.stderr.write(f"{error}\n")
            return 1
    finally:
        conn.close()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(result.data)
    for fmt in dict.fromkeys(args.also):
        sibling = args.out.with_suffix(f".{fmt}")
        sibling.write_bytes(workbook_csv(result) if fmt == "csv" else workbook_json(result))
        sys.stdout.write(f"wrote {sibling}\n")
    layout = "pooled, answers on their own sheet" if result.pooled else "two runs side by side"
    sys.stdout.write(
        f"wrote {args.out}\n"
        f"  {result.rows} rows from {len(result.runs)} run(s), {result.answers} answer(s)\n"
        f"  {result.flagged} row(s) carry a Note\n"
        f"  layout: {layout}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
