# Open Media Hub — Initial Engineering Audit

**Audit state:** In progress
**Date:** 2026-12-10
**Release status:** BLOCKED
**Recovery point:** `dd668dd` (`main` matches `origin/main`; worktree was clean at audit start)

This is an evidence-based audit, not a claim that every repository path has been reviewed or every gate has passed. Findings will be updated as code paths are traced and fixes are verified. No production deployment or destructive Docker cleanup was performed.

## Architecture inventory

| Component | Location | Responsibility and connections | Initial status |
| --- | --- | --- | --- |
| Next.js frontend | `apps/web` | Login/registration and a single workspace page; calls the API through same-origin `/api/v1`, uses SSE for job events, and uploads via XHR | Typecheck and lint pass; workflows/pages and browser E2E are incomplete |
| FastAPI API | `services/api/app` | Authentication, sessions, job CRUD, admin controls, provider policy, uploads, rate limits, and database access | 42 backend tests pass; contract coverage and some account/admin workflows remain incomplete |
| PostgreSQL | `db` service in `docker-compose.yml` | Users, sessions, jobs, audit records, shared rate-limit buckets; Alembic migrations live under `services/api/migrations` | Current container healthy; clean migration and upgrade/rollback coverage still needs confirmation |
| Download worker | `services/api/app/workers/download.py` | Claims URL jobs, fetches through the egress proxy, validates media signatures, and stores media in the shared media volume | Container healthy; worker heartbeat and external permitted-source workflow remain unverified |
| Conversion worker | `services/api/app/workers/convert.py` | Claims uploaded/downloaded media and invokes FFmpeg/FFprobe for supported outputs | Clean image build passed in CI; Trivy found high/critical OS packages; output validation and heartbeat remain open |
| Egress proxy | `infrastructure/egress-proxy` | CONNECT-only HTTPS gateway; applies host allowlist and public-IP DNS checks before connecting to an address | Container healthy; deployment egress behavior has not been independently exercised |
| Reverse proxy | `infrastructure/caddy` | Routes `/api/*` and `/health` to FastAPI and other traffic to Next.js; only service publishing host ports | Clean image build passed in CI; Trivy found one unresolved high-severity Go dependency finding; Caddy is absent from the previously observed running Compose stack |
| Backup service | `infrastructure/backup` | Creates PostgreSQL custom dumps, checks the dump, optionally encrypts with age and uploads to S3-compatible storage | Container healthy; real off-site upload/restore is unverified |

Intended data paths are browser → Caddy → web/API; API → PostgreSQL; API/upload and workers → shared media volume; download worker → egress proxy → explicitly allowlisted hosts; conversion worker → PostgreSQL/media/FFmpeg; backup service → PostgreSQL and optional external backup storage.

## Initial repository and environment evidence

- Repository root: `/workspaces/my-site`; remote: `https://github.com/amiyaprotham001/my-site`.
- Branch `main` and `origin/main` both point to `dd668dd` at audit start; worktree and index are clean.
- `git diff --check` and `git diff --cached --check` passed at audit start.
- There are 69 tracked project files and no tracked `.github/workflows` files.
- The project declares Python `>=3.12,<3.14`. Python 3.12.3 is available, but the workspace `.venv` reports Python 3.14.2 and is not a valid test environment for this project.
- Docker reports seven running services healthy. This is not proof that the currently committed source has been clean-built or deployed.
- `docker compose ps --all` shows that Caddy is not running. The seven running services have health checks passing, but the reverse proxy is absent and no current end-to-end entrypoint is available.
- `docker compose --env-file .env.example config --quiet` passed. This checks configuration rendering only; it does not start or validate each service.
- The filesystem has 771 MB free of 32 GB. Docker reports 14.93 GB of build cache, including 1.529 GB marked reclaimable. No cache or running service was removed; cleanup requires specific user approval.
- Prior release evidence recorded frontend build/dependency-audit and PostgreSQL concurrency probes passing. Backend tests and frontend typecheck/lint have been rerun during this audit; the frontend build/audit and PostgreSQL concurrency probes have not been rerun.
- Current backend verification: `cd services/api && PYTHONPATH=. DATABASE_URL=sqlite+aiosqlite:////tmp/omh-test.db /tmp/omh-py312/bin/python -m pytest -q` — **42 passed**, one Starlette/httpx deprecation warning.
- Current frontend verification: `cd apps/web && npm run typecheck && npm run lint && npm audit --audit-level=moderate` passed with zero vulnerabilities; `npm run build` also passed. A fresh `npm ci` was not rerun because dependency manifests were unchanged.
- GitHub Actions run `48503697764` on commit `5b708de` passed frontend checks, backend tests/dependency audit, migrations, Compose validation, secret scanning, and all seven clean image builds. Trivy failed the API (47 high), conversion worker (71 high, 3 critical), and Caddy (1 high) image gates; web, PostgreSQL, egress-proxy, and backup scans passed.

## Initial findings

### Critical

- GitHub Actions run `48503697764` found **3 critical vulnerabilities** in the conversion-worker image: mbedTLS `CVE-2026-115490` and `CVE-2026-116375`, and libxml2 `CVE-2026-6653`. The Debian OS packages require an upstream fix or a secure base-image change before release.

### High / release blockers

1. **Final-image scans block release.** CI clean-built all seven images, but Trivy reports high/critical findings in the API, conversion-worker, and Caddy images. After setuptools was upgraded from 80.9.0 to 84.2.1, the latest scan no longer reported the prior bundled `jaraco.context`/`wheel` findings. Debian OS findings remain (API 47 high; conversion worker 71 high and 3 critical), as does Caddy's `go-jose/v3` high finding.
2. **Release verification remains incomplete.** No Playwright suite, current-source load test, live authorized-source transfer, real off-site backup restore, or independent penetration test is evidenced.
3. **Product scope is intentionally limited.** URL metadata analysis, playlists, account settings, user-facing password change/account deletion, and dedicated privacy/terms/FAQ pages are not implemented as frontend workflows. Social-platform downloads remain disabled or official-export-only.
4. **CI runs, but the security gate fails.** GitHub Actions run `48503697764` passed frontend/backend checks, migration upgrade/rollback, Compose validation, Gitleaks, and all image builds. The exact-image Trivy gate failed for API, conversion-worker, and Caddy; no Playwright or load-test jobs exist yet.
5. **Worker health is shallow.** Compose health checks for workers validate database connectivity, not active queue processing or heartbeat freshness. Worker recovery is implemented, but deployed liveness/alerting is not established.
6. **Off-site recovery is not proven.** Backup scripts implement encryption/upload/read-back verification, but no real off-site endpoint and isolated restore drill are evidenced.

### Medium / needs reproduction and verification

1. **Frontend API client is centralized; contract validation remains open.** `apps/web/lib/api.ts` now owns the request helper and shared response types. Success responses are still trusted via TypeScript assertions rather than runtime-validated or generated from OpenAPI, and dedicated contract tests have not been added.
2. **SSE resource lifetime — fixed and regression-tested.** The event stream now opens and closes a database session per poll, and its authentication/route dependencies use function scope so they do not hold request sessions open for the stream. `test_job_event_stream_releases_database_sessions_between_polls` asserts there are no active sessions during the wait between polls.
3. **Request error responses are inconsistent.** Security middleware returns plain text for origin/rate-limit rejections while FastAPI handlers use JSON error bodies.
4. **Admin UI is not full-featured.** The API supports search and offset pagination, but the page loads only the first 100 users and first 50 audit records; it has no filters or page navigation and does not expose all system-health details.
5. **Output verification is incomplete.** FFprobe currently checks that output format metadata is non-empty, not that the expected container/streams match the requested output.
6. **Current local Python environment is mismatched.** Use Python 3.12.3 (or supported 3.13) for tests rather than the ignored Python 3.14 `.venv`.
7. **Frontend workflows and accessibility require a complete pass.** Only the root workspace and admin pages exist. Focus-visible and reduced-motion styles are now present, but several route families in the master prompt do not have dedicated pages; keyboard/screen-reader behavior, contrast, mobile layouts, browser behavior, SSE reconnects, and visible error states still need browser tests.
8. **Rate-limit client identity needs proxy-chain verification.** The API selects the rightmost `X-Forwarded-For` value. Verify Caddy’s forwarded-header behavior and ensure no untrusted network can reach the API directly before treating the value as authoritative.

## Verified frontend/API surface (initial pass)

Frontend calls observed in `apps/web/app/page.tsx`:

| Frontend operation | Backend route |
| --- | --- |
| Load current user | `GET /api/v1/auth/me` |
| Register / log in / log out | `POST /api/v1/auth/register`, `/login`, `/logout` |
| Create/list jobs | `POST /api/v1/jobs`, `GET /api/v1/jobs` |
| Receive job progress | `GET /api/v1/jobs/{job_id}/events` (SSE) |
| Upload file | `POST /api/v1/uploads` |
| Cancel/retry/delete job | `POST /api/v1/jobs/{job_id}/cancel`, `/retry`; `DELETE /api/v1/jobs/{job_id}` |
| Download output | `GET /api/v1/jobs/{job_id}/file` |

Admin calls observed in `apps/web/app/admin/page.tsx`:

| Frontend operation | Backend route |
| --- | --- |
| Health, users, audit logs, provider policy | `GET /api/v1/admin/health`, `/admin/users`, `/admin/audit-logs`, `/providers` |
| User changes | `PATCH /api/v1/admin/users/{user_id}` |
| Admin 2FA | `POST /api/v1/admin/2fa/setup`, `/confirm`, `/disable` |

The current frontend request payloads and displayed response fields were compared manually with the relevant Pydantic request/response schemas; no mismatch was found in the covered routes. This is not generated or runtime contract validation, does not cover every API error shape, and does not replace browser tests.

## Prioritized remediation

1. Finish field-level API contract checks and test current source with Python 3.12.3 and the existing Node dependencies.
2. Reproduce and fix high-impact API/worker lifecycle, cancellation, storage, and browser defects with focused regression tests.
3. Add generated/runtime-validated API contract types and contract tests; only add product workflows supported by verified backend behavior and provider policy.
4. Complete SSRF/proxy trust, session, file-isolation, worker recovery, and migration security tests.
5. Execute the new least-privilege CI workflow, then add Playwright and load-test gates after implementing those test suites.
6. Resolve the high/critical findings from CI scans and rerun the exact-image scan gates. The updated setuptools build requirement is verified in CI, but the Debian package and Caddy findings remain.
7. Verify encrypted off-site backup restoration in a separate database, then execute browser and load tests in a safe environment.
8. Create the requested deployment/runbook/rollback/disaster-recovery documents and update readiness only from executed evidence.

## Outstanding review

This initial audit has not completed line-by-line review of all API, migration, worker, Docker, frontend, and test files. It does not claim independent penetration testing, production readiness, or complete defect discovery.

## Fixes verified during the audit

| Issue | Correction | Evidence |
| --- | --- | --- |
| Long-lived job-event responses could retain database connections while polling | Added stream-specific function-scoped authentication and route dependencies; the streaming generator opens a fresh session per poll and closes it before waiting | `services/api/tests/test_api_security.py::test_job_event_stream_releases_database_sessions_between_polls` passes |
| A first attempt to scope the shared `current_user` dependency function-wide broke transactional updates (notably admin 2FA setup/confirmation) | Reverted the global scope change and applied the shorter lifetime only to the streaming route | Full backend suite passes: **42 passed**, one Starlette/httpx deprecation warning |
| Frontend user/admin views duplicated API helpers and model declarations | Centralized request/error handling and shared user/job/admin response types in `apps/web/lib/api.ts` | `cd apps/web && npm run typecheck && npm run lint` passes; production build and generated OpenAPI type validation remain outstanding |
| No continuous verification pipeline existed | Added `.github/workflows/ci.yml` with pinned action commits and test, migration, audit, Compose, secret-scan, and image-build/scan jobs | GitHub Actions run `48503697764`: non-container checks and all clean image builds passed; three image scans failed on high/critical findings |
