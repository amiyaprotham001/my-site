# Public Launch Checklist

The current-source GitHub CI gates pass, but the application is **not yet approved for public production deployment**. Complete every remaining item and attach evidence before launch.

## Build and source control

- [x] Push the hardening changes to `chore/production-hardening` and review the changed files; current head: `431519b010a04bf54b5e0ff65aca1eae4f1678f5`.
- [x] Build every image from clean repository Dockerfiles with `--pull --no-cache` (CI run `48564736569`).
- [x] Run frontend install, TypeScript, ESLint, production build, and npm audit (CI run `48564736569`).
- [x] Run backend tests, Python dependency audit, migration upgrade/downgrade/re-upgrade, and Compose validation (CI run `48564736569`; **43 backend tests passed**).
- [x] Pass the configured HIGH/CRITICAL Trivy gate for all seven exact built images: API, conversion worker, Caddy, web, PostgreSQL, egress proxy, and backup (CI run `48564736569`).
- [x] Pass Gitleaks secret scanning (CI run `48564736569`).
- [ ] Resolve the ESLint 9 deprecation warning when Next.js' transitive lint plugins officially support ESLint 10; current lint passes, but ESLint 10 produces peer-range warnings.

## Security and deployment

- [ ] Perform and document an independent threat model and penetration test.
- [ ] Verify egress restrictions and approved-host behavior from the actual deployment environment.
- [ ] Configure production secrets, HTTPS, secure cookies, a real public hostname, firewall rules, and administrator TOTP.
- [ ] Verify only Caddy is publicly reachable on the real host and all internal ports remain private.
- [ ] Export audit events to protected, monitored storage if tamper resistance is required.
- [ ] Confirm production worker heartbeats, alerts, and disk-capacity monitoring.

## Operations and recovery

- [ ] Configure encrypted off-host backups with real operator-supplied credentials.
- [ ] Verify remote checksum/read-back and a full restore into an isolated environment.
- [ ] Schedule recurring restore drills and retain evidence.
- [ ] Run production-like load, resource-exhaustion, restart, and recovery tests.
- [ ] Confirm scaling the database and workers to separate hosts requires configuration changes only, not code rewrites.

## Product and browser verification

- [ ] Run browser-level tests for invitation/registration, login/logout, upload, queue, cancellation, retry, history, file download, and administrator workflows.
- [ ] Verify mobile and responsive UI/UX in real browsers.
- [ ] Exercise video, audio, SRT/WebVTT, JPEG, and PNG workflows with fixtures and verify outputs using FFprobe or equivalent; PNG is not yet reverified against the current candidate.
- [ ] Verify upload progress, cancellation, failure cleanup, temporary-file expiry, and per-user isolation in a current full Compose deployment.
- [ ] Verify a real authorized media source transfer without circumventing source restrictions.
- [ ] Do not advertise metadata analysis, playlist support, or unsupported social-platform downloads until implemented and policy-reviewed.

See [VERIFICATION.md](VERIFICATION.md) for the evidence and known limitations. Current status: **CI PASSED; PUBLIC RELEASE BLOCKED pending operational acceptance.**
