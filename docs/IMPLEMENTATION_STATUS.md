# Implementation Status

This status reflects the current repository and the verification recorded in [VERIFICATION.md](VERIFICATION.md). Completion of local workflows does not imply production readiness.

## Current engineering audit

**Phase:** Initial repository audit complete; contract/security review and incremental fixes in progress
**Recovery point:** `dd668dd` on `main` (also `origin/main` at audit start)
**Worktree:** The stabilization changes were pushed in `63749e6`; follow-up security scan fixes are in progress
**Verified change:** Job-event streaming now releases database sessions between polls; regression test and full backend suite pass (**42 passed**, one deprecation warning).
**Initial findings:** See [FINAL_AUDIT.md](FINAL_AUDIT.md). API contract, worker lifecycle, complete security review, clean image builds, CI, browser/load testing, and isolated off-site restore remain open.

| Capability | Status | Notes |
| --- | --- | --- |
| Single-VPS Docker Compose deployment | Implemented | Frontend, API, PostgreSQL, download worker, conversion worker, restricted egress proxy, backup service, and Caddy are separate services |
| Private service networking and public exposure | Implemented in Compose | Caddy alone publishes ports; the database and workers have no host bindings |
| Non-root containers and worker isolation | Configured; partially runtime-verified | Web and PostgreSQL non-root execution passed; CI clean-built all images. Conversion worker has no public egress network and has CPU, memory, process, timeout, and filesystem controls |
| Direct URL downloads | Restricted | HTTPS, exact administrator allowlist, media-signature validation, redirect revalidation, and restricted proxy; external transfer not verified here |
| Local media uploads | Implemented | Authenticated multipart upload, size/body limits, signature checks, private UUID paths, job quotas, and cleanup |
| Video/audio conversions | Implemented and locally exercised | FFmpeg/FFprobe conversion runs in the isolated worker |
| Subtitle workflows | Implemented and locally exercised | SRT/WebVTT upload conversion and subtitle-track extraction |
| Thumbnail generation | Implemented and locally exercised | JPEG output exercised; PNG is available but was not separately exercised |
| User authentication, sessions, authorization | Implemented and tested | Secure session cookie options, origin validation, ownership checks, and audit events |
| Administrator management | Implemented | User suspension, job/storage quota editing, provider policy display, audit log viewing, and optional TOTP UI/API |
| Storage and processing quotas | Implemented and tested | In-flight upload/download bytes are reserved under a per-user database lock; a PostgreSQL concurrency probe rejected simultaneous oversubscription |
| Rate limiting | Implemented and tested | Atomic, database-backed sliding-window counters are shared across API instances; PostgreSQL probe accepted exactly 10 of 20 concurrent requests at a limit of 10 |
| Worker recovery and health | Partial | Stale-job retry/recovery and cleanup are tested; all Compose services have health checks and failed backup runs exit for restart, but download/conversion worker heartbeats are not monitored |
| Database backups and recovery | Implemented; off-site operations unverified | `age` encryption, S3-compatible upload, checksum/read-back verification, fail-closed production configuration, and recovery instructions exist; local dump integrity and encryption round-trip passed, but no real off-site bucket/restore drill was available |
| URL metadata analysis and playlists | Not implemented | No metadata is fabricated; no playlist extraction |
| Social-platform downloads | Disabled / official-export-only | No bypass or unauthorized platform-download support |
| Independent security audit | Not completed | Required before public launch; no independent penetration test is claimed |
| Browser end-to-end/load testing | Not completed | No Playwright suite or production-like load test; an earlier k6 smoke run exercised an older API image only |
| Container vulnerability status | Blocked | CI run `48502269014`: web, PostgreSQL, egress-proxy, and backup passed; API reported 47 high, conversion worker 71 high/3 critical, and Caddy 1 high. Setuptools is now pinned to 84.2.1 to replace vulnerable bundled metadata; a fresh scan is pending |
| Reproducible container build from current source | Clean builds verified in CI | All seven images built from clean Dockerfiles with `--pull --no-cache` in GitHub Actions; exact-image Trivy scans still block release |
| CI verification | Executed; security gate failed | Run `48502269014` passed frontend/backend tests and audits, migration upgrade/rollback, Compose, secret scanning, and all clean builds; API/conversion/Caddy Trivy scans failed |
| Frontend API contract client | Partial | Request/error handling and shared response types are centralized in `apps/web/lib/api.ts`; runtime schema validation, generated OpenAPI types, and dedicated contract tests remain outstanding |
| Complete Git review baseline | Stabilization changes pushed | Commits `63749e6` and `52efe2b`; the updated setuptools pin is awaiting commit and CI |

## Release status

**Status: BLOCKED. Do not expose this installation publicly.** API, conversion-worker, and Caddy images have unresolved high/critical findings; off-site backup restoration and browser E2E/load testing are incomplete. Follow [PRODUCTION_READINESS_REPORT.md](PRODUCTION_READINESS_REPORT.md) and [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md).
