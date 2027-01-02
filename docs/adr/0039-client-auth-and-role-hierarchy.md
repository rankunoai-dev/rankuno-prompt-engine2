# ADR 0039 — Client authentication and role hierarchy

**Status:** accepted
**Date:** 2026-12-31

## Context

The engine was originally protected by a single site-wide Basic-auth
credential (ADR 0018). To serve client-facing deliverables (the
"c-deliverable" UI mode), we need:

1. Per-user accounts with passwords rather than a shared team credential.
2. A role hierarchy — master > analyst > client — where clients see only
   their assigned projects and cannot mutate data.
3. Project isolation: a client user can only read projects listed in their
   `project_ids` and is blocked from all other routes with 404.

## Decision

A second auth layer, `ClientAuthMiddleware`, replaces `BasicAuthMiddleware`
when `CLIENT_AUTH_ENABLED=true`. It accepts:

- **Bearer tokens** issued by `POST /api/auth/login` for user accounts
  stored in SQLite (scrypt-hashed passwords, SHA-256-hashed session tokens,
  30-day expiry).
- **Basic auth** for the existing team credential, synthesised as a
  master-role user so the team can still administer accounts.

### Public paths when client auth is active

The following paths are reachable without any credential:

| Path | Reason |
|------|--------|
| `/api/health` | Load-balancer probe (unchanged from ADR 0018) |
| `/api/auth/login` | The login form itself |
| `/`, `/assets/*`, `/favicon.ico` | The SPA shell that renders the login page |

All other paths require a valid Bearer token or Basic credential. This
intentionally differs from ADR 0018's "only `/api/health` is public" rule
because the login page cannot work if it is itself behind auth.

### Role hierarchy

| Role | Can see | Can mutate | Can manage users |
|------|---------|-----------|------------------|
| master | all projects | yes | yes |
| analyst | all projects | yes | no |
| client | assigned projects only | no (read-only) | no |

### Bootstrap

When no users exist and `CLIENT_BOOTSTRAP_PASSWORD` (≥ 12 chars) is set, the
app seeds a master account named `admin` at startup.

### Session lifecycle

- Tokens are stored as SHA-256 hashes; the raw token is returned only at login.
- Changing a user's role or password invalidates all their sessions.
- The last master account cannot be demoted or deleted.
- `POST /api/auth/logout` invalidates one session; expired sessions are
  cleaned up at startup.

## Consequences

- The OpenAPI schema now includes `/api/auth/*`, `/api/admin/users*` and
  `/api/demo/project` routes. `openapi.json` and `schema.d.ts` must be
  regenerated with `CLIENT_AUTH_ENABLED=true`.
- The UI honours the user's role: client users are forced into
  `c-deliverable` mode; team users can toggle between modes.
- Costs are fully hidden from client users (403 on `/api/costs`, null on
  `estimated_cost_usd` in run rows).
