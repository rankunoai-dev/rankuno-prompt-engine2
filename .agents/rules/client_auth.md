# Client auth public paths (ADR 0039)

When `CLIENT_AUTH_ENABLED=true`, the `ClientAuthMiddleware` replaces
`BasicAuthMiddleware`. The following paths are intentionally public
(reachable without any credential):

| Path               | Reason                                           |
|--------------------|--------------------------------------------------|
| `/api/health`      | Load-balancer probe (unchanged from ADR 0018)    |
| `/api/auth/login`  | The login form needs to reach this endpoint      |
| `/`, `/assets/*`, `/favicon.ico` | The SPA shell that renders the login page |

All other API paths require a valid Bearer token or Basic credential.

This extends the ADR 0018 rule ("only `/api/health` is public") for the
client-auth mode only. When `CLIENT_AUTH_ENABLED=false`, the original
rule still applies.
