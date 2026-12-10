# Production Readiness Report

**Verification date:** 2026-12-10
**Final status: BLOCKED**

Do not expose Open Media Hub publicly. Core backend/frontend checks pass, but two high-severity findings remain in the scanned upstream Caddy image. A custom patched Caddy build could not complete because the shared Docker filesystem ran out of space. API and conversion-worker images could not be clean-built because Docker's pip requests to PyPI repeatedly failed TLS negotiation, and key release verification (browser E2E, production-like load, and off-site restore) is incomplete.

This report records executed checks only. It does not claim independent penetration testing or production deployment readiness.

## Completed verification

| Check | Result |
| --- | --- |
| Backend suite | **41 passed** on Python 3.12.3 |
| Python dependency audit | `pip-audit -r services/api/requirements.lock`: no known vulnerabilities |
| Frontend | `npm ci`, TypeScript, ESLint, production build, and `npm audit --audit-level=moderate` passed; NPM audit reported zero vulnerabilities |
| Frontend container | Clean build passed; runtime smoke test returned HTTP 200; runtime npm/corepack tools removed |
| Compose | Configuration validated; all eight services define health checks; only Caddy publishes ports |
| Database | Non-root PostgreSQL image built and served a query; Alembic migrations 0001–0004 applied to disposable PostgreSQL |
| Concurrency | PostgreSQL accepted one of two concurrent 60-byte reservations against a 100-byte per-user quota, rejected oversubscription, and isolated another user. Shared rate limiting accepted exactly 10 of 20 concurrent requests with a limit of 10 |
| Backup | Disposable PostgreSQL dump passed `pg_restore --list`; the backup success marker/health check passed; age encryption/decryption round-trip passed; required-offsite mode failed closed when configuration was absent |
| Other image checks | Trivy found zero high/critical vulnerabilities in the current web, PostgreSQL, egress-proxy, and backup images |
| Source hygiene | `.env` and generated-artifact ignore rules checked; `.env.example` remains reviewable. The index contains staged source additions; this verification did not stage or commit files. `git diff --check` passes for the worktree; `git diff --cached --check` reports pre-existing whitespace in staged additions |

Earlier local media verification exercised MP4 upload, MP3 extraction, SRT extraction/conversion, and JPEG thumbnail output. It did not verify PNG output or an external authorized-source transfer.

## Security findings

### Caddy — release blocker

The Caddy base and builder are pinned to Caddy 2.11.9. Trivy scanning of the stock 2.11.9 image reported **2 high, 0 critical** findings: `go-jose/v3` v3.0.5 (no fix version listed) and `golang.org/x/net` v0.60.0 (a fix is listed at v0.62.0). The Dockerfile attempts to replace x/net with v0.63.0, but a clean `docker build --pull --no-cache` failed during Go compilation with `no space left on device` in `/tmp/go-build...`, even after limiting package parallelism. No custom image was produced or scanned, and the `go-jose/v3` finding remains unresolved. Do not waive these findings without a verified patched build and documented security approval.

### Other images

The web, PostgreSQL, egress-proxy, and backup images report zero high/critical findings in the scans performed. The PostgreSQL image now runs as `postgres` and omits the vulnerable `gosu` binary. The web runtime no longer contains npm/corepack build tooling.

API and conversion-worker images were **not** produced from the final Dockerfiles, so their current-source image vulnerability status is unknown. Previous scans of older cached images are not evidence for the final source.

## Failed or incomplete checks

- **API and conversion clean builds:** The builds applied Debian security package updates, then pip repeatedly failed fetching pinned `setuptools==80.9.0` from PyPI with `SSLError(SSLEOFError: UNEXPECTED_EOF_WHILE_READING)`. The attempts were stopped after repeated identical transport failures. Build both images on a network-enabled builder or trusted package mirror, then scan those exact images.
- **Git review:** The index contains staged source additions, while the current Caddy Dockerfile also has an unstaged modification. This verification did not stage or commit files. `git diff --cached --check` reports existing staged whitespace in Markdown hard-break lines and a test file's trailing blank line; the index was left unchanged. Untracked files are not included in either diff.
- **Off-site backup:** No S3-compatible endpoint or credentials were supplied. Upload, remote checksum/read-back verification, encrypted off-site restore, and a current restore drill were not executed. The age round-trip used a disposable local identity that was not exposed.
- **Browser and load testing:** No Playwright E2E suite or production-like k6/resource-exhaustion test was run. An earlier bounded k6 health smoke test used an older API image and does not qualify as current-source load verification.
- **Independent assessment:** No independent penetration test was performed.
- **Product scope:** URL metadata analysis and playlists are not implemented. Social-platform downloads remain disabled or official-export-only; no unauthorized support is claimed.
- **Operational gaps:** Download/conversion worker heartbeats, production alerts, disk-capacity monitoring, public-hostname TLS/secrets/firewall checks, and cross-host scaling drills remain unverified. Worker health checks currently do not establish active queue-processing heartbeats.
- **Toolchain maintenance:** ESLint 9.39.5 passes lint but is deprecated. ESLint 10.16.0 was tested and reverted because Next.js' current transitive plugins declare peer ranges only through ESLint 9.

## Required blockers before release

1. Establish a trusted PyPI route; clean-build and scan the final API and conversion images.
2. Produce and scan a custom Caddy image that resolves the two high findings; separately resolve or formally approve the `go-jose/v3` finding.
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
