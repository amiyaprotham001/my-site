# Public Launch Checklist

The application is not production-ready until every required item below is completed and evidence is recorded.

## Build and source control

- [ ] Add the intended application and infrastructure source to version control and review the complete diff.
- [ ] Build every image from the repository Dockerfiles on a clean CI or network-enabled builder.
- [x] Pin base-image digests and record local build results for the images that built.
- [ ] Resolve the ESLint 9 deprecation warning after Next.js' transitive lint plugins declare ESLint 10 support; ESLint 10 currently triggers peer-range warnings.
- [ ] Run backend, frontend, migration, and Compose checks from a clean checkout (the current source is mostly untracked).

## Security

- [ ] Perform and document an independent threat model and penetration test.
- [ ] Scan every final container image and all language dependencies; resolve high findings. Stock Caddy 2.11.9 has two high findings; its patched custom build failed for lack of disk space. API/conversion images could not be rebuilt and rescanned.
- [x] Run backend tests for SSRF, DNS rebinding, redirects, private-IP destinations, path traversal, upload signatures, command injection, CSRF, authentication bypass, IDOR, rate limiting, quotas, and SSE session lifetime (42 passed).
- [ ] Validate egress restrictions and allowed-host behavior from the actual deployment environment.
- [ ] Configure production secrets, HTTPS, secure cookies, a real public hostname, firewall rules, and administrator TOTP.
- [x] Reserve in-flight uploads/downloads against per-user storage quota; PostgreSQL concurrency probe confirmed simultaneous oversubscription is rejected.
- [x] Move rate limiting to shared database storage; PostgreSQL concurrency probe confirmed atomic enforcement across 20 concurrent requests.
- [ ] Export audit events to protected, monitored storage if tamper resistance is required.

## Operations and recovery

- [ ] Configure encrypted off-host backups and verify a full restore into an isolated environment.
- [ ] Schedule recurring restore drills and retain evidence.
- [ ] Add download/conversion worker heartbeats, service alerts, disk-capacity alerts, and production resource-exhaustion tests.
- [x] Verify that only Caddy is publicly reachable and all internal ports remain private in the Compose configuration.
- [ ] Confirm scaling the database and workers to separate hosts requires configuration changes only, not code rewrites.

## Product verification

- [ ] Run browser-level authentication, upload, queue, cancellation, retry, history, file-download, and administrator workflows.
- [ ] Exercise video, audio, SRT/WebVTT, JPEG, and PNG workflows with generated fixtures and verify outputs using FFprobe or equivalent; PNG and browser E2E remain unverified.
- [ ] Verify upload progress, failure cleanup, temporary-file expiry, and per-user isolation in a current full Compose deployment.
- [ ] Do not advertise metadata analysis, playlist support, or social-platform download support until implemented and policy-reviewed.

See [VERIFICATION.md](VERIFICATION.md) for the executed checks and exact limitations. The current release status is **BLOCKED**.
