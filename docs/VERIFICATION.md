# Engineering Verification and Security Review

**Verification date:** 2026-12-10
**Result:** **BLOCKED — not production-ready.**

This verification covers the current source, 42 backend tests, frontend checks, targeted disposable-PostgreSQL tests, and CI clean builds/scans. It does not constitute an independent penetration test or production deployment verification. See [PRODUCTION_READINESS_REPORT.md](PRODUCTION_READINESS_REPORT.md) for the release decision.

## Checks completed

| Area | Result |
| --- | --- |
| Backend environment | Python 3.12; dependencies defined in `services/api/pyproject.toml` |
| Backend tests | **42 passed** on Python 3.12.3; one Starlette/httpx deprecation warning |
| Python dependency audit | `pip-audit -r services/api/requirements.lock`: no known vulnerabilities |
| Frontend | TypeScript, ESLint, production build, and `npm audit --audit-level=moderate` passed after current source changes; NPM audit reported zero vulnerabilities. Fresh `npm ci` was not rerun because dependency manifests were unchanged |
| Frontend runtime image | Current source built cleanly in GitHub Actions and Trivy reported zero high/critical findings; an earlier HTTP smoke test returned 200 |
| Compose configuration | Valid; all eight services define health checks; only Caddy publishes ports |
| Docker builds | GitHub Actions run `48502269014` clean-built all seven images with `--pull --no-cache`; local build attempts had previously been constrained by PyPI TLS and disk |
| Caddy image | Current custom Caddy build passed in CI; Trivy found **1 high, 0 critical** (`go-jose/v3` v3.0.5, CVE-2026-116587). The x/net v0.63.0 replacement resolved its earlier finding |
| Other scanned images | Web, PostgreSQL, egress proxy, and backup passed. API scan found 47 high; conversion-worker scan found 71 high and 3 critical. A setuptools 84.2.1 update is pending a repeat scan |
| PostgreSQL image and migrations | Non-root image started and served queries. Alembic migrations 0001–0004 applied to disposable PostgreSQL |
| PostgreSQL concurrency | Simultaneous 60-byte reservations against a 100-byte per-user quota admitted only one; another user remained isolated. Shared limiter admitted exactly 10 of 20 concurrent requests at a limit of 10 |
| Backup workflow | Disposable PostgreSQL dump passed `pg_restore --list`; success-marker health check passed; age encryption/decryption round-trip passed without exposing the private identity; required-offsite mode failed closed without configuration |
| Earlier local media workflows | Previously exercised MP4 upload, MP3 extraction, SRT extraction/conversion, and JPEG thumbnail; PNG and external authorized-source transfer were not verified in this run |
| Git hygiene | `.env`, dependency/build outputs, backup data, and key patterns are ignored; `.env.example` remains reviewable. Commit `63749e6` was pushed; follow-up Dockerfile and report changes are in progress and remain subject to review before push |

`npm ci` warns that ESLint 9.39.5 is no longer supported. ESLint 10.16.0 was tested, but Next.js' current transitive React/import/accessibility plugins declare peer support only through ESLint 9, so that upgrade was reverted rather than leaving an unsupported dependency combination.

## Security test coverage

The 42 backend tests cover registration, authentication, sessions, CSRF origin validation, shared rate limiting, optional administrator TOTP, user/job ownership, cross-user file isolation, job creation/cancellation/retry/deletion, audit events, quota reservations, stale worker recovery, upload content and request-size limits, subtitle validation, path traversal, and SSE database-session release between polls. Provider tests cover exact HTTPS host allowlists, blocked social-provider policies, redirect destination validation, private/IP URL rejection, media signatures, and command-argument injection attempts. PostgreSQL-specific concurrent quota/rate-limit probes also passed independently of the SQLite unit-test fixtures.

Compose validation confirms only Caddy has host port bindings and all services have health checks. The conversion worker has no public Docker network. PostgreSQL and the web runtime image were exercised directly as non-root. A complete current Compose deployment was not started or promoted.

The audit reran `docker compose --env-file .env.example config --quiet` successfully. A read-only `docker compose ps --all` check showed seven older services healthy and no Caddy container; therefore the currently running stack does not provide a complete reverse-proxied application. No service was restarted or replaced.

GitHub Actions run `48502269014` passed frontend install/typecheck/lint/build/audit, backend tests/dependency audit, migrations, Compose validation, secret scanning, and all clean image builds. Its Trivy gate failed for API, conversion-worker, and Caddy; no overall CI success is claimed.

## Remaining blockers and unverified behavior

- **Caddy has one high-severity finding in the current custom CI image:** `go-jose/v3` v3.0.5, CVE-2026-116587, with no fix version listed. Do not waive it without documented security approval and verified evidence.
- **API and conversion image scans remain release blockers.** Clean builds passed in CI, but Trivy reported 47 high for API and 71 high/3 critical for conversion-worker. The first scan found vulnerable bundled metadata in setuptools 80.9.0; the build requirement is now 84.2.1 and requires a repeat scan. Resolve remaining findings without suppressing the gate.
- Commits `63749e6` and `52efe2b` were pushed to `main`; the setuptools 84.2.1 update has not yet been committed.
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
.venv/bin/python -m pip install setuptools==84.2.1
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
