# Decision 0002: persistent Platform identities and permission-scoped roles

## Status

Implemented locally; API contract review is required before merge.

## Context

The original Platform shell accepted fixed `.env` identities and kept JWTs only
in React memory. It could not retain users created by administrators, provide
self-service signup, or preserve a session on page reload. Forecast and Anomaly
services also accept only their existing built-in JWT roles.

## Decision

- Seed built-in roles and Argon2id bootstrap users into PostgreSQL once; keep
  administrator-created roles and users in PostgreSQL thereafter.
- Public signup always creates an `operator` account. Admin APIs create custom
  role names that inherit one built-in role and may only use a subset of its
  permissions.
- JWTs include the built-in service role plus the assigned role name and
  permission list. The gateway checks permissions, then issues five-minute
  service-compatible JWTs for existing Forecast and Anomaly upstreams.
- Store the browser access token in `sessionStorage`; verify it with
  `/api/v1/auth/me` after a page reload. It remains bounded by the one-hour JWT
  expiry and current browser tab.
- Publish Platform Swagger only on host loopback at `127.0.0.1:8001`.
- Keep Anomaly candidate promotion behind the owner-reviewed model gate. The
  UI reports the service's specific missing-champion reason when not ready.

## Consequences

The `platform` PostgreSQL schema stores Argon2 hashes and role permissions; it
never returns hashes through API responses. Admins can create users and roles
from the console or documented API. Browser sessions survive refreshes but are
not shared between tabs. Disabling an account or changing a role does not revoke
already-issued JWTs before their one-hour expiry.

## Contract review before merge

The additive `contracts/api/platform.yaml` endpoints are `/api/v1/auth/register`,
`GET/POST /api/v1/platform/users`, and `GET/POST /api/v1/platform/roles`. Console
and any API clients that consume Platform auth or management endpoints must
review the additions before merge. Existing routes and built-in service roles
remain available.
