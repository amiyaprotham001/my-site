# Security Policy

Only process media the user owns or is legally authorized to use. Never attempt to bypass DRM, private access controls, paywalls, CAPTCHAs, or platform rate limits.

## Runtime controls

- Caddy is the only public service.
- PostgreSQL and workers use private Docker networks and publish no host ports.
- API, workers, Caddy, and backup services run as non-root users.
- Conversion has no external Docker network.
- Downloading is routed through an allowlisted HTTPS egress gateway.
- Direct URLs must use HTTPS, standard port 443, exact administrator allowlisted hosts, and a permitted media signature.
- Redirects are revalidated.
- Download, duration, concurrency, and storage limits are configurable.
- FFmpeg and FFprobe execute in a separate, resource-limited worker.
- Session cookies are HTTP-only and can be marked secure behind HTTPS.
- CSRF origin and per-IP request limits are enforced.
- Security headers and audit records are enabled.

## Secrets

Never commit `.env` or secret values. Generate strong PostgreSQL and session secrets out of band. `TOTP_ENCRYPTION_KEY` must be a valid Fernet key.

Before public launch, a maintainer must:

1. Complete a threat model and external penetration test.
2. Verify SSRF, DNS rebinding, redirect, file-signature, authentication, ownership, and CSRF test cases.
3. Scan container and language dependencies.
4. Verify backups are restorable.
5. Confirm only Caddy publishes ports.
6. Rotate bootstrap and test credentials.
