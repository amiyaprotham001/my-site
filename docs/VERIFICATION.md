# Engineering Verification and Security Review

**Verification date:** 2026-12-10  
**Verified commit:** `431519b010a04bf54b5e0ff65aca1eae4f1678f5`  
**GitHub Actions:** [Run 48564736569](https://github.com/amiyaprotham001/my-site/actions/runs/48564736569) — **SUCCESS**  
**Result:** **CI VERIFIED; PUBLIC RELEASE STILL BLOCKED BY UNVERIFIED LIVE OPERATIONS.**

This record distinguishes CI evidence from live deployment evidence. The current run passed frontend, backend, dependency, Compose, secret, clean-build, and configured image vulnerability checks. It does not constitute a production deployment, browser E2E run, current-source load test, isolated off-site restore, or independent penetration test.

## Checks completed on the current CI head

| Area | Result |
| --- | --- |
| Frontend install | `npm ci` passed. ESLint 9.39.5 emitted a deprecation warning; the supported Next.js plugin peer ranges have not yet been updated for ESLint 10. |
| Frontend quality | TypeScript, ESLint, Next.js production build, and `npm audit --audit-level=moderate` passed. |
| Backend tests | **43 passed, 1 warning in 5.15s**. |
| Python dependency audit | `pip-audit -r requirements.lock` passed. |
| Database migrations | CI migration upgrade, downgrade to base, and re-upgrade passed against disposable PostgreSQL. |
| Compose | `docker compose config --quiet` passed. All eight services define health checks; only Caddy publishes host ports. |
| Secret scanning | Gitleaks passed. |
| Clean Docker builds | All seven images built using `docker build --pull --no-cache` in GitHub Actions. |
| Trivy image security gate | API, conversion worker, Caddy, web, PostgreSQL, egress proxy, and backup all passed the configured HIGH/CRITICAL gate on the exact built images. Lower severities were outside this gate; do not interpret this as a zero-finding scan at every severity. |
| API and conversion worker | Pinned Python Alpine-based builds succeeded; final images remove build-only packages and run as non-root. |
| Caddy | Build from pinned upstream Caddy commit `31f9f0cb99491fdd1a27f82793b78d216c5b2a76` succeeded; the prior `go-jose/v3` high finding no longer blocks the configured gate. |
| Earlier PostgreSQL probes | Concurrent quota reservation and shared rate-limit probes passed against disposable PostgreSQL. |
| Earlier backup probes | Local dump integrity and `age` encryption/decryption round-trip passed. This does not verify remote upload or off-site restoration. |

## Regression and security coverage

The backend test suite includes registration/authentication/session behavior, CSRF origin validation, shared rate limiting, optional administrator TOTP, user/job ownership, cross-user file isolation, job creation/cancel/retry/delete, audit events, quota reservations, stale worker recovery, upload size/content validation, subtitle validation, path traversal, and SSE database-session release between polls. Provider tests cover HTTPS host allowlists, blocked social-platform policies, redirect validation, private/IP URL rejection, media signatures, and command-argument injection attempts.

The frontend now ignores stale admin search/pagination responses, retains automatic EventSource reconnection on transient errors, and clears private job state/closes private event streams on logout or authentication expiry.

## Still unverified — release blockers

- **Browser E2E:** No Playwright/browser-level verification of the current full Compose deployment for authentication, uploads, queue lifecycle, retries, downloads, administration, and responsive behavior.
- **Live host:** Production hostname, Caddy certificate issuance/renewal, secure-cookie behavior, real secrets, firewall rules, admin TOTP enrollment, and public exposure were not tested on an operator-controlled host.
- **Off-site backups:** No real S3-compatible endpoint/credentials were supplied. Off-site upload, remote checksum/read-back, and encrypted isolated restore remain unverified.
- **Load and observability:** No current-source k6 or resource-exhaustion test. Worker heartbeat markers/health checks exist in the project, but actual production alerting, disk-capacity monitoring, and incident response are unverified.
- **Media behavior:** External authorized-source transfer and PNG output were not verified in this run. Playlist extraction and URL metadata analysis are not implemented; social-platform downloads remain disabled or official-export-only.
- **Independent security assessment:** No independent penetration test or external threat-model review was performed.
- **API contract validation:** Request/error handling and shared response types are centralized, but generated OpenAPI types, runtime success-payload validation, and dedicated contract tests remain outstanding.
- **Toolchain:** ESLint 9.39.5 passes but is deprecated. ESLint 10 was not retained because Next.js' current transitive plugins declare peer ranges only through ESLint 9.
- **Running stack:** The earlier read-only inspection showed seven older services healthy and no Caddy container. No service was restarted or replaced during this audit; a complete running reverse-proxied deployment was not verified.

## Local startup recipe

From the repository root, copy `.env.example` to `.env`, replace placeholders, configure a real `PUBLIC_HOST` and matching `PUBLIC_ORIGIN`, and specify only exact approved hosts in `DIRECT_MEDIA_HOSTS`.

```sh
docker compose config --quiet
docker compose up -d --build
docker compose run --rm api python -m app.cli
```

The first command validates configuration. The second starts the services; the third interactively creates the initial administrator. These commands have **not** been run against production as part of this verification. See [SECURITY.md](../SECURITY.md) and [RECOVERY.md](RECOVERY.md).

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
