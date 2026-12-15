# 0027 — Push gate and reviewer agents

**Date**: 2026-12-14 · **ADR**: 0030

## Built

`scripts/push_gate.py`, `.githooks/pre-push`, `scripts/bootstrap.ps1`, five `review-*` agents, two
importable rulesets, `CODEOWNERS`, a UI job and a drift step in CI, `CONTRIBUTING.md`.

## Bugs found and fixed

- CI installed `.[dev]` without `ui`, so `mypy` failed on every push. It now installs both.
- `openpyxl` was imported by the workbook module but never declared; a production image built from
  that code would not have started.
- `test_fetched_not_cited_card_reaches_insights` used a fixed September date through a 30-day window
  and began failing in October. It now uses a recent date.
- Windows checkouts had CRLF endings, which failed prettier and would break the hook's shebang.
- `README.md` told people to run `scripts/bootstrap.ps1`, which did not exist.

## Explicitly not done

- The reviewers do not run on GitHub.
- The rulesets are files until the owner imports them in the repository settings.
