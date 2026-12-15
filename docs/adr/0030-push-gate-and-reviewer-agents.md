# ADR 0030 — A pre-push gate with reviewer agents, enforced again on `main`

**Date**: 2026-12-14
**Status**: Accepted

## Context

Four interns join a repository that one person has been pushing straight to `main`, which deploys
to production. No git hook was installed, `main` was unprotected, and CI had been red on every
recent push because it installed neither the web packages nor `openpyxl`, so a failure meant nothing.

## Decision

Two layers, because each covers what the other cannot.

1. **On the laptop, before any push** (`.githooks/pre-push` → `scripts/push_gate.py`): branch rules,
   secret and file scan, the full pipeline, then five reviewer agents (`.claude/agents/review-*.md`)
   run headless with read-only tools. Any blocker or major finding stops the push. A reviewer that
   cannot run has not approved. Reviewer instructions are read from `origin/main`, so a branch
   cannot soften its own reviewer.
2. **On GitHub** (`.github/rulesets/`, `.github/CODEOWNERS`, `ci.yml`): changes reach `main` only by a
   pull request with green CI and the owner's approval; no branch can be force-pushed.

## Consequences

- Git lets anyone skip a hook with `--no-verify`, and GitHub cannot run checks before accepting a
  push to a feature branch. Layer 1 is therefore fast feedback; layer 2 is the guarantee. Unreviewed
  code can reach someone's own branch, never `main`.
- The reviewer agents do not run on GitHub: that needs a paid API key held as a repository secret.
- Each person needs Claude Code signed in, and each push uses some of their allowance.
- Reviewers are models. They miss things, which is why the owner's approval stays mandatory.

## Alternatives considered

- **Hook only**: skippable, so not a guarantee.
- **Restricting pushes to all branches by ruleset**: would stop interns sharing work at all.
