# Engineering Verification and Security Review

**Verification date:** 2026-12-10
**Result:** **BLOCKED — not production-ready.**

This verification covers the current source, 42 backend tests, frontend checks, targeted disposable-PostgreSQL tests, and locally built images. It does not constitute an independent penetration test or production deployment verification. See [PRODUCTION_READINESS_REPORT.md](PRODUCTION_READINESS_REPORT.md) for the release decision.

## Checks completed

| Area | Result |
| --- | --- |
| Backend environment | Python 3.12; dependencies defined in `services/api/pyproject.toml` |
| Backend tests | **42 passed** on Python 3.12.3; one Starlette/httpx deprecation warning |
| Python dependency audit | `pip-audit -r services/api/requirements.lock`: no known vulnerabilities |
| Frontend | TypeScript, ESLint, production build, and `npm audit --audit-level=moderate` passed after current source changes; NPM audit reported zero vulnerabilities. Fresh `npm ci` was not rerun because dependency manifests were unchanged |
| Frontend runtime image | An earlier clean build and HTTP smoke test returned 200; runtime npm/corepack tools were removed and Trivy found zero high/critical findings. The current source revision has not been rebuilt into a fresh image |
| Compose configuration | Valid; all eight services define health checks; only Caddy publishes ports |
| Docker builds | Clean web, PostgreSQL, and backup image builds passed. API and conversion builds applied Debian security updates, then repeatedly failed retrieving pinned setuptools from PyPI with `SSLEOFError: UNEXPECTED_EOF_WHILE_READING`; no final images were produced. A clean Caddy 2.11.9 custom build failed during Go compilation with `no space left on device` |
| Caddy image | Trivy scan of stock Caddy 2.11.9 reported **2 high, 0 critical** findings (`go-jose/v3` v3.0.5 and `golang.org/x/net` v0.60.0). The custom x/net v0.63.0 replacement has not been built or scanned |
| Other scanned images | Trivy reports zero high/critical findings for web, PostgreSQL, egress proxy, and backup; API/conversion could not be rebuilt and rescanned |
| PostgreSQL image and migrations | Non-root image started and served queries. Alembic migrations 0001–0004 applied to disposable PostgreSQL |
| PostgreSQL concurrency | Simultaneous 60-byte reservations against a 100-byte per-user quota admitted only one; another user remained isolated. Shared limiter admitted exactly 10 of 20 concurrent requests at a limit of 10 |
| Backup workflow | Disposable PostgreSQL dump passed `pg_restore --list`; success-marker health check passed; age encryption/decryption round-trip passed without exposing the private identity; required-offsite mode failed closed without configuration |
| Earlier local media workflows | Previously exercised MP4 upload, MP3 extraction, SRT extraction/conversion, and JPEG thumbnail; PNG and external authorized-source transfer were not verified in this run |
| Git hygiene | `.env`, dependency/build outputs, backup data, and key patterns are ignored; `.env.example` remains reviewable. The repository was clean at audit start; current audit edits are unstaged/untracked. Worktree and cached whitespace checks pass; untracked files require direct review |

`npm ci` warns that ESLint 9.39.5 is no longer supported. ESLint 10.16.0 was tested, but Next.js' current transitive React/import/accessibility plugins declare peer support only through ESLint 9, so that upgrade was reverted rather than leaving an unsupported dependency combination.

## Security test coverage

The 42 backend tests cover registration, authentication, sessions, CSRF origin validation, shared rate limiting, optional administrator TOTP, user/job ownership, cross-user file isolation, job creation/cancellation/retry/deletion, audit events, quota reservations, stale worker recovery, upload content and request-size limits, subtitle validation, path traversal, and SSE database-session release between polls. Provider tests cover exact HTTPS host allowlists, blocked social-provider policies, redirect destination validation, private/IP URL rejection, media signatures, and command-argument injection attempts. PostgreSQL-specific concurrent quota/rate-limit probes also passed independently of the SQLite unit-test fixtures.

Compose validation confirms only Caddy has host port bindings and all services have health checks. The conversion worker has no public Docker network. PostgreSQL and the web runtime image were exercised directly as non-root. A complete current Compose deployment was not started or promoted.

The audit reran `docker compose --env-file .env.example config --quiet` successfully. A read-only `docker compose ps --all` check showed seven older services healthy and no Caddy container; therefore the currently running stack does not provide a complete reverse-proxied application. No service was restarted or replaced.

The new CI workflow was syntax-parsed locally but has not yet been executed by GitHub Actions; no remote CI result is claimed.

## Remaining blockers and unverified behavior

- **Caddy has two high-severity findings in the scanned stock 2.11.9 image:** `go-jose/v3` v3.0.5 and `golang.org/x/net` v0.60.0. The Dockerfile replaces x/net with v0.63.0, but a clean custom build exhausted the shared filesystem during Go compilation; no patched image was produced or scanned. The `go-jose/v3` finding also remains unresolved. Do not waive findings without documented security approval and verified evidence.
- **API and conversion images remain unbuilt from current Dockerfiles.** Both clean builds repeatedly failed while Docker's pip attempted to fetch `setuptools==80.9.0` from PyPI, reporting TLS `SSLEOFError: UNEXPECTED_EOF_WHILE_READING`. They therefore could not be scanned as final images. Complete the builds on a network-enabled builder with a trusted package mirror.
- The repository was clean at audit start; current audit edits are unstaged/untracked. No staging, commit, or push was performed in this audit. Diff checks do not inspect untracked files.
- No independent penetration test, Playwright/browser E2E suite, or production-like k6/resource-exhaustion test was performed. An earlier bounded k6 smoke run exercised an older API image and is not release evidence for the current source.
- No external permitted media transfer was attempted. URL metadata analysis and playlists are not implemented; social-platform downloads remain disabled or official-export-only.
- The backup worker now records a successful backup marker and its health check verifies freshness. An actual S3-compatible endpoint/credentials were unavailable; off-site upload, remote integrity verification, and an encrypted off-site restore remain unverified. A prior local dump restore was performed against an older migration revision, not the current off-site workflow.
- Download and conversion worker health checks do not expose active worker heartbeats; stale-job retry logic is covered by tests, but deployed liveness monitoring and alerting remain incomplete.
- Production Caddy/TLS, production secrets, firewall rules, external audit-log protection, administrator TOTP enrollment, disk alerts, and cross-host scaling were not tested in a live deployment.
- The Next.js lint toolchain passes, but its currently supported ESLint 9 line emits a deprecation warning. ESLint 10 caused peer-range warnings from Next.js' current plugins and was not retained.

## Local startup

From the repository root, copy `.env.example` to `.env`, replace every placeholder, set a real `PUBLIC_HOST` and matching `PUBLIC_ORIGIN`, and configure only exact authorized hosts in `DIRECT_MEDIA_HOSTS`. Then:

```sh
docker compose up -d --build
docker compose run --rm api python -m app.cli
```

The first command starts the separate web, API, database, download worker, conversion worker, egress proxy, backup service, and Caddy. Only Caddy publishes ports. The second command interactively creates the initial administrator. See [SECURITY.md](../SECURITY.md) and [RECOVERY.md](RECOVERY.md).

Backend development and tests:

```sh
cd services/api
python3.12 -m venv .venv
.venv/bin/python -m pip install setuptools==80.9.0
.venv/bin/python -m pip install --require-hashes -r requirements-test.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
PYTHONPATH=. DATABASE_URL=sqlite+aiosqlite:////tmp/omh-test.db .venv/bin/python -m pytest -q
```

Frontend verification:

```sh
cd apps/web
npm ci
npm run typecheck
npm run lint
npm run build
npm audit --audit-level=moderate
```
