# Production Readiness Report

**Verification date:** 2026-12-10  
**Current CI head:** `431519b010a04bf54b5e0ff65aca1eae4f1678f5`  
**CI run:** [48564736569](https://github.com/amiyaprotham001/my-site/actions/runs/48564736569) — **SUCCESS**  
**Release status: BLOCKED — CI gates pass, but live operational release checks remain incomplete.**

Do not expose Open Media Hub publicly yet. The current branch now passes the complete GitHub Actions workflow: frontend checks, backend tests and dependency audit, Compose validation, secret scanning, seven clean image builds, and all configured high/critical Trivy image gates. This does **not** establish that the service has been deployed, browser-tested end-to-end, load-tested, or restored from a real off-site backup.

This report records executed evidence only. It does not claim an independent penetration test or production deployment.

## Verified on the current CI head

| Area | Result |
| --- | --- |
| Frontend | `npm ci`, TypeScript, ESLint, Next.js production build, and `npm audit --audit-level=moderate` passed in run `48564736569`. ESLint 9.39.5 emits a deprecation warning; ESLint 10 was not adopted because current Next.js plugins declare incompatible peer ranges. |
| Backend | **43 passed, 1 warning** in 5.15 seconds; Python dependency audit passed. |
| Database migrations | CI migration upgrade, downgrade-to-base, and re-upgrade checks passed. |
| Compose | Compose configuration validation passed; all eight services define health checks and only Caddy publishes host ports. |
| Secrets | Gitleaks secret scan passed. |
| Container builds | All seven images built from clean Dockerfiles with `--pull --no-cache`. |
| Container vulnerability gate | All seven exact built images passed the configured Trivy **HIGH/CRITICAL** gate: API, conversion worker, Caddy, web, PostgreSQL, egress proxy, and backup. This means no findings at the gate's configured severities; it is not a claim that every image has zero findings at every severity. |
| API and conversion images | Migrated to a pinned Python 3.12 Alpine base; clean builds and high/critical scans passed. Build-only toolchains are removed from the final stage, and the runtime remains non-root. |
| Caddy | Custom image now builds from upstream Caddy security commit `31f9f0cb99491fdd1a27f82793b78d216c5b2a76`, which removes the vulnerable `go-jose/v3` dependency; clean build and high/critical scan passed. |
| Backend regression coverage | Includes the SSE database-session lifetime regression test and other API security, quota, worker-recovery, upload, and authorization tests. |
| Earlier operational probes | Disposable PostgreSQL quota/rate-limit concurrency probes and local backup encryption/dump-integrity checks passed in the earlier audit. They are not substitutes for a current production restore drill. |

## Changes completed on this branch

- Admin account search and pagination, debounced search, responsive administration UI, and stale-response protection.
- Structured API error responses and regression assertions.
- Frontend loading/accessibility/responsive improvements from the existing hardening work.
- SSE reconnection now preserves browser-managed retry after transient failures.
- Logout and authentication expiry invalidate pending job refreshes, clear private job state, and close private EventSource connections.
- API and conversion-worker images use the pinned Alpine base and pass current image security gates.
- Caddy uses the pinned upstream dependency-removal commit and passes its current image security gate.
- Existing worker/job lifecycle, quota, rate-limit, backup, and security hardening remains documented in the linked verification checklist.

## Remaining blockers before a public release

1. **Browser E2E:** No current Playwright/browser suite has verified signup/invitation, login/logout, upload, queue status, cancellation, retry, deletion, file download, admin search, quota edits, and mobile/responsive workflows against the full current Compose stack.
2. **Live deployment:** A real hostname, TLS certificate issuance/renewal, production cookie settings, firewall/network exposure, production secrets, and administrator TOTP enrollment have not been verified on the actual host.
3. **Backup recovery:** No operator-provided S3-compatible endpoint/credentials were available. Off-site upload, remote checksum/read-back, and a full encrypted restore into an isolated environment remain unverified.
4. **Load and observability:** No current-source production-like load/resource-exhaustion test was run. Production alerts, disk-capacity monitoring, and worker heartbeat alerting need deployment verification.
5. **Media workflows:** External authorized-source transfer and PNG thumbnail output were not re-exercised in this run. Metadata analysis and playlists are not implemented; unsupported social-platform downloads remain disabled or official-export-only.
6. **Independent assessment:** No independent threat-model review or penetration test is claimed.
7. **API contract tooling:** Shared frontend request/error handling exists, but generated OpenAPI types, runtime response validation, and a dedicated contract test suite remain incomplete.
8. **Toolchain maintenance:** ESLint 9.39.5 passes but is deprecated. Upgrade when the Next.js lint plugin peer ranges support ESLint 10 without warnings.

## Deployment decision

**Do not merge or deploy publicly solely because CI is green.** Keep the pull request in draft until the browser E2E, live-host/TLS/secrets, off-site restore, monitoring, and media verification items above have evidence recorded. The earlier read-only inspection found seven older services healthy but no Caddy container; this audit did not restart, replace, or promote any live service.

## Local verification commands

From the repository root, create `.env` from `.env.example`, replace every placeholder with strong operator-managed values, set a real `PUBLIC_HOST` and matching `PUBLIC_ORIGIN`, configure exact approved hosts in `DIRECT_MEDIA_HOSTS`, and review [SECURITY.md](../SECURITY.md) and [RECOVERY.md](RECOVERY.md).

```sh
docker compose config --quiet
docker compose up -d --build
docker compose run --rm api python -m app.cli
```

These commands are a deployment procedure to be performed and verified by the operator. They were not run against a production host in this audit.

Backend tests:

```sh
cd services/api
python3.12 -m venv .venv
.venv/bin/python -m pip install setuptools==84.2.1
.venv/bin/python -m pip install --require-hashes -r requirements-test.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
PYTHONPATH=. DATABASE_URL=sqlite+aiosqlite:////tmp/omh-test.db .venv/bin/python -m pytest -q
```

Frontend checks:

```sh
cd apps/web
npm ci
npm run typecheck
npm run lint
npm run build
npm audit --audit-level=moderate
```
