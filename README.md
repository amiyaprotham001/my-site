# Open Media Hub

Open Media Hub is a self-hostable, invite-only media processing application for files and URLs that the user owns or is authorized to use.

> **Release status: BLOCKED.** Do not expose this installation publicly yet. See the [production readiness report](docs/PRODUCTION_READINESS_REPORT.md) for unresolved image vulnerabilities, build limitations, and unverified operations.

## Architecture

- `apps/web`: Next.js user interface, including local uploads and administrator controls
- `services/api`: FastAPI authentication, uploads, jobs, quotas, history, and audit API
- `services/conversion-worker`: isolated FFmpeg/FFprobe worker
- `download-worker`: PostgreSQL-backed direct-media download worker
- `infrastructure/egress-proxy`: restricted HTTPS destination gateway
- `db`: PostgreSQL
- `db-backup`: scheduled PostgreSQL backups
- `caddy`: the only public reverse proxy

The conversion worker supports local uploads, video/audio conversion, subtitle extraction and SRT/WebVTT conversion, and thumbnail generation. Direct downloads are limited to HTTPS hosts configured by the administrator. URL metadata analysis, playlists, and social-platform downloading are not supported. See [the implementation status](docs/IMPLEMENTATION_STATUS.md), [verification report](docs/VERIFICATION.md), and [release checklist](docs/RELEASE_CHECKLIST.md) for tested behavior and blockers.

## Start on one VPS

1. Copy `.env.example` to `.env`.
2. Replace every placeholder secret and set `PUBLIC_HOST` and `PUBLIC_ORIGIN`.
3. Configure `DIRECT_MEDIA_HOSTS` only with exact hosts you are authorized to support.
4. Start the stack:

```sh
docker compose up -d --build
```

The public HTTP and HTTPS ports belong only to Caddy. Database and worker ports are not published. Create the first administrator through the API container:

```sh
docker compose run --rm api python -m app.cli
```

See [SECURITY.md](SECURITY.md) for controls and [docs/RECOVERY.md](docs/RECOVERY.md) for backup recovery.

The GitHub Actions workflow runs on pushes and pull requests. Run `48503697764` for commit `5b708de` passed frontend/backend checks, migrations, secret scanning, and clean image builds, but failed the high/critical container scan gate; see the [production readiness report](docs/PRODUCTION_READINESS_REPORT.md). Do not expose this installation publicly while release blockers remain.

## Development

Backend tests:

```sh
cd services/api
python3.12 -m venv .venv
.venv/bin/python -m pip install setuptools==84.2.1
.venv/bin/python -m pip install --require-hashes -r requirements-test.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
PYTHONPATH=. DATABASE_URL=sqlite+aiosqlite:////tmp/omh-test.db .venv/bin/python -m pytest
```

Frontend build:

```sh
cd apps/web
npm ci
npm run typecheck
npm run lint
npm run build
npm audit --audit-level=moderate
```
