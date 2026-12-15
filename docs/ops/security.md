# Security hardening and quick pen-test pass (Dec 2026)

## What is in place

| Area | Implementation |
| --- | --- |
| Auth rate limit | `AuthenticationThrottle` 10/min/IP on sign-in, sign-up, magic code, LDAP (pre-existing, extended to `/auth/ldap/sign-in/`) |
| API rate limit | DRF `UserRateThrottle` 1500/min per signed-in user and `AnonRateThrottle` 30/min per IP (`REST_FRAMEWORK` in settings/common.py; env `API_USER_RATE_LIMIT`, `API_ANON_RATE_LIMIT`) |
| Security headers (API) | `plane.middleware.security_headers`: CSP `default-src 'none'; frame-ancestors 'none'`, Permissions-Policy, CORP; Django: X-Frame-Options DENY, nosniff, Referrer-Policy strict-origin-when-cross-origin, HSTS (https only) |
| Security headers (web) | `apps/proxy/Caddyfile.ce` `header` block: HSTS, X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy, CSP `frame-ancestors`/`base-uri`/`object-src` |
| Sessions | HttpOnly, Secure when https, SameSite=Lax, 7 day age (`SESSION_COOKIE_AGE`), admin session 1 hour, sessions deleted when a user is anonymised |
| Audit trail | `plane.audit`: sign-in/out/failures, member and role changes, project and workspace changes, API tokens, webhooks, exports, deletes, workflow changes, SSO group sync, GDPR actions |
| SSO | OIDC with PKCE, nonce, JWKS signature verification, refuses unverified e-mail; LDAP behind a setting (needs `ldap3`) |

A full web CSP (script-src) is not set: the React app uses inline bootstrap scripts; adding a nonce-based policy is a
follow-up. The Caddy policy only restricts framing, base URI and plugins.

## OWASP Top 10 quick pass on the fork endpoints

| # | Check | Result |
| --- | --- | --- |
| A01 Broken access control | Called every route under `/api/{support,time,workitems,agile,branding,slack,reports,workflows,jql,checklists,realtime,audit}/` without a session with GET/POST/PATCH/DELETE (456 requests, `docs/ops/scripts/pentest_unauth.py`, run with `docker cp` then `manage.py shell < file`). All answered 401/403/404. Only exception: `GET /api/branding/public/<slug>/` returns 200 by design (login page branding). Audit/GDPR endpoints verified admin-only by tests. | OK |
| A02 Crypto failures | Instance secrets (OIDC secret, LDAP bind password) stored `is_encrypted`. Cookies Secure over https. | OK |
| A03 Injection | LDAP filter input escaped (`escape_filter_chars`), JSON mapping parsed with `json.loads` only, CSV export neutralises formula cells (`=`, `+`, `-`, `@`). ORM everywhere in new code. | OK |
| A04 Insecure design | GDPR anonymise needs the target's e-mail typed as confirmation, refuses self, refuses users in other workspaces unless instance admin. | OK |
| A05 Misconfiguration | Headers added above; `DEBUG` off in production; Mailpit only in the local compose file. | OK, see follow-ups |
| A07 Auth failures | Brute force throttled, OIDC `state` + `nonce` + PKCE, algorithms allow-list (no `none`/HS*), deactivated/bot accounts refused by the shared adapter. | OK |
| A08 Integrity | OIDC ID token verified (iss, aud, exp, iat, sub, nonce). Group mapping can only add or raise memberships, never touches the workspace owner. | OK |
| A09 Logging | Audit log; auth failures recorded with the error code (not the password). | OK |
| A10 SSRF | OIDC discovery URL is set by the instance admin only, http/https only. | Accepted |

## Follow-ups (not done)

- SAML is not implemented: it needs `python3-saml` and the native `xmlsec` library in the image. Use OIDC (Azure AD and
  Keycloak both speak it) until the image can carry them.
- Web CSP with script nonces.
- API-token requests (`/api/v1/`) are not in the audit log yet (session requests are).
- Per-IP login lockout after repeated failures is rate limiting only; add account lockout if the policy requires it.
