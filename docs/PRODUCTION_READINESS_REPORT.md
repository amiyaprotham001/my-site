# Production Readiness Report

**Verification date:** 2026-12-10
**Final status: BLOCKED**

Do not expose Open Media Hub publicly. GitHub Actions clean-built all seven images, and frontend/backend checks pass, but the exact-image Trivy gate failed: API had 47 high findings, conversion worker had 71 high and 3 critical findings, and Caddy had 1 high finding. Browser E2E, production-like load, and off-site restore are also incomplete. The API/conversion Dockerfiles now pin patched build-tool packages; a new scan is pending.

This report records executed checks only. It does not claim independent penetration testing or production deployment readiness.

## Completed verification

| Check | Result |
| --- | --- |
| Backend suite | **42 passed** on Python 3.12.3 after adding an SSE database-session lifetime regression test |
| Python dependency audit | `pip-audit -r services/api/requirements.lock`: no known vulnerabilities |
| Frontend | TypeScript, ESLint, production build, and `npm audit --audit-level=moderate` passed after the current source changes; NPM audit reported zero vulnerabilities. A fresh `npm ci` was not rerun because dependency manifests were unchanged |
| Frontend container | Current source built cleanly in GitHub Actions and its Trivy scan reported zero high/critical findings |
| Compose | Configuration validated; all eight services define health checks; only Caddy publishes ports |
| Database | Non-root PostgreSQL image built and served a query; Alembic migrations 0001–0004 applied to disposable PostgreSQL |
| Concurrency | PostgreSQL accepted one of two concurrent 60-byte reservations against a 100-byte per-user quota, rejected oversubscription, and isolated another user. Shared rate limiting accepted exactly 10 of 20 concurrent requests with a limit of 10 |
| Backup | Disposable PostgreSQL dump passed `pg_restore --list`; the backup success marker/health check passed; age encryption/decryption round-trip passed; required-offsite mode failed closed when configuration was absent |
| Clean Docker builds | GitHub Actions run `48502269014` built all seven images from clean Dockerfiles using `--pull --no-cache` |
| Trivy scans | Web, PostgreSQL, egress-proxy, and backup images passed. API had 47 high; conversion worker had 71 high and 3 critical; Caddy had 1 high |
| Source hygiene | `.env` and generated-artifact ignore rules checked; `.env.example` remains reviewable. Commit `63749e6` was pushed; follow-up Dockerfile and report changes are in progress and remain subject to review before push |

Earlier local media verification exercised MP4 upload, MP3 extraction, SRT extraction/conversion, and JPEG thumbnail output. It did not verify PNG output or an external authorized-source transfer.

The audit also corrected job-event streaming so the database session is released between polls; the regression test asserts no stream polling session remains open while waiting. The complete backend suite now passes 42 tests.

## Security findings

### Caddy — release blocker

The Caddy base and builder are pinned to Caddy 2.11.9. The clean CI build of the custom image succeeded; its Trivy scan reports **1 high, 0 critical** finding: `github.com/go-jose/go-jose/v3` v3.0.5, CVE-2026-116587, with no fix version listed. The Dockerfile's x/net v0.63.0 replacement removed the earlier x/net finding. Do not waive the remaining finding without a verified fix or documented security approval.

### Other images

The web, PostgreSQL, egress-proxy, and backup images report zero high/critical findings in the scans performed. The PostgreSQL image now runs as `postgres` and omits the vulnerable `gosu` binary. The web runtime no longer contains npm/corepack build tooling.

The current API and conversion-worker images were produced by clean CI builds, so their image status is known. Trivy reported **47 high, 0 critical** for the API, and **71 high, 3 critical** for the conversion worker. The API scan includes Debian OS packages such as util-linux, SQLite, ncurses, and systemd; the worker scan additionally includes critical findings in libxml2 and mbedTLS. The first run also flagged `jaraco.context` 5.3.0 and `wheel` 0.45.1; the Dockerfiles now explicitly pin their patched versions, pending a new clean scan. Do not suppress these findings to make the gate pass.

## Failed or incomplete checks

- **Image scan gate:** GitHub Actions run `48502269014` clean-built every image. Trivy failed API (47 high), conversion worker (71 high, 3 critical), and Caddy (1 high). The first API/worker scan also flagged vulnerable build-tool metadata; patched versions are now pinned in those Dockerfiles and need a new CI scan.
- **Git review:** Commit `63749e6` was pushed to `main`. Follow-up scan fixes are being prepared; do not treat that initial commit as a release candidate.
- **Off-site backup:** No S3-compatible endpoint or credentials were supplied. Upload, remote checksum/read-back verification, encrypted off-site restore, and a current restore drill were not executed. The age round-trip used a disposable local identity that was not exposed.
- **Browser and load testing:** No Playwright E2E suite or production-like k6/resource-exhaustion test was run. An earlier bounded k6 health smoke test used an older API image and does not qualify as current-source load verification.
- **CI:** GitHub Actions run `48502269014` passed frontend (`npm ci`, typecheck, lint, build, npm audit), backend tests and pip audit, migrations, Compose validation, Gitleaks, and all seven clean builds. It failed the API, conversion-worker, and Caddy Trivy gates as described above.
- **Independent assessment:** No independent penetration test was performed.
- **Product scope:** URL metadata analysis and playlists are not implemented. Social-platform downloads remain disabled or official-export-only; no unauthorized support is claimed.
- **Operational gaps:** Download/conversion worker heartbeats, production alerts, disk-capacity monitoring, public-hostname TLS/secrets/firewall checks, and cross-host scaling drills remain unverified. Worker health checks currently do not establish active queue-processing heartbeats.
- **Current active stack:** A read-only `docker compose ps --all` check showed seven older services healthy but no Caddy container. Compose configuration validates, but the active stack has no reverse proxy and is not end-to-end available. No services were started or replaced during this audit.
- **API contract generation:** Frontend request handling and response types are centralized, but success payloads are still TypeScript assertions rather than generated/runtime-validated OpenAPI contracts; no dedicated frontend/API contract test suite exists.
- **Toolchain maintenance:** ESLint 9.39.5 passes lint but is deprecated. ESLint 10.16.0 was tested and reverted because Next.js' current transitive plugins declare peer ranges only through ESLint 9.

## Required blockers before release

1. Re-run clean API/conversion builds and scans with the patched build-tool versions; resolve all remaining high/critical findings, including the three critical worker findings.
2. Resolve or formally approve the remaining Caddy `go-jose/v3` high finding with documented evidence; do not waive it solely to clear CI.
3. Add all intended source files to version control and review the complete diff; keep secrets and generated files excluded.
4. Run Playwright authentication/upload/job/admin flows, current-source load/resource tests, and the complete SSRF/auth/IDOR/file-isolation suite against the deployment candidate.
5. Configure a real encrypted off-site destination, verify remote checksums and a restore into a separate database, and schedule recurring restore drills.
6. Verify real authorized media transfer and complete media coverage, including PNG, without claiming unsupported platform downloads.
7. Complete production hostname/TLS, secret management, worker heartbeat/alerting, disk capacity, and cross-host migration checks.
8. Re-run all checks from a clean checkout and update this report only with executed evidence.

## Local startup

From the repository root, copy `.env.example` to `.env`, replace all placeholder values, and configure a local `PUBLIC_HOST`/`PUBLIC_ORIGIN`. Then:

```sh
docker compose config --quiet
docker compose up -d --build
docker compose run --rm api python -m app.cli
```

Only Caddy publishes host ports. This is a local verification recipe, **not** approval to deploy publicly.

Backend tests:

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
