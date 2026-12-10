import asyncio
import os
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.database import get_db
from app.main import app
from app.models import AuditLog, Base, Job, RateLimitBucket, User, utcnow
from app.storage import remove_job_files


@pytest.fixture
def client(tmp_path):
    database_path = tmp_path / "api-tests.sqlite3"
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{database_path}",
        poolclass=NullPool,
    )
    test_sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def create_tables():
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    asyncio.run(create_tables())

    async def override_get_db():
        async with test_sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.state.test_sessions = test_sessions
    app.state.test_media_root = tmp_path / "media"
    app.state.test_media_root.mkdir()
    from app.settings import get_settings

    get_settings.cache_clear()
    original_media_root = os.environ.get("MEDIA_ROOT")
    os.environ["MEDIA_ROOT"] = str(app.state.test_media_root)
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        del app.state.test_sessions
        del app.state.test_media_root
        if original_media_root is None:
            os.environ.pop("MEDIA_ROOT", None)
        else:
            os.environ["MEDIA_ROOT"] = original_media_root
        get_settings.cache_clear()
        asyncio.run(engine.dispose())


def register(client: TestClient, email: str) -> TestClient:
    response = client.post(
        "/api/v1/auth/register",
        headers={"Origin": "http://testserver"},
        json={
            "email": email,
            "password": "a secure password 123",
            "invite_code": "test-invite-code",
        },
    )
    assert response.status_code == 201
    return client


def test_registration_csrf_session_and_logout(client):
    bad_origin = client.post(
        "/api/v1/auth/register",
        headers={"Origin": "https://attacker.example"},
        json={"email": "a@example.com", "password": "a secure password 123", "invite_code": "test-invite-code"},
    )
    assert bad_origin.status_code == 403
    assert bad_origin.json() == {"detail": "Request origin rejected"}

    bad_invite = client.post(
        "/api/v1/auth/register",
        headers={"Origin": "http://testserver"},
        json={"email": "a@example.com", "password": "a secure password 123", "invite_code": "wrong"},
    )
    assert bad_invite.status_code == 403

    register(client, "a@example.com")
    cookie = next(cookie for cookie in client.cookies.jar if cookie.name == "omh_session")
    assert cookie.has_nonstandard_attr("HttpOnly")
    assert client.get("/api/v1/auth/me").status_code == 200
    assert client.post("/api/v1/auth/logout", headers={"Origin": "http://testserver"}).status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401


def test_job_ownership_cancel_retry_and_delete(client):
    register(client, "owner@example.com")
    created = client.post(
        "/api/v1/jobs",
        headers={"Origin": "http://testserver"},
        json={
            "url": "https://media.example.test/video.mp4",
            "output_format": "mp4",
            "authorized": True,
        },
    )
    assert created.status_code == 202
    job_id = created.json()["id"]

    with TestClient(app) as other_client:
        register(other_client, "other@example.com")
        assert other_client.get(f"/api/v1/jobs/{job_id}").status_code == 404
        assert other_client.get(f"/api/v1/jobs/{job_id}/file").status_code == 404
        assert other_client.post(f"/api/v1/jobs/{job_id}/cancel", headers={"Origin": "http://testserver"}).status_code == 404

    media_root: Path = app.state.test_media_root
    (media_root / f"{job_id}.source").write_bytes(b"temporary")
    cancelled = client.post(
        f"/api/v1/jobs/{job_id}/cancel",
        headers={"Origin": "http://testserver"},
    )
    assert cancelled.status_code == 200
    assert not (media_root / f"{job_id}.source").exists()

    async def set_failed():
        async with app.state.test_sessions() as session:
            job = await session.get(Job, UUID(job_id))
            job.status = "failed"
            await session.commit()

    asyncio.run(set_failed())
    retried = client.post(
        f"/api/v1/jobs/{job_id}/retry",
        headers={"Origin": "http://testserver"},
    )
    assert retried.status_code == 202
    assert retried.json()["status"] == "pending"

    file_path = media_root / f"{job_id}.mp4"
    file_path.write_bytes(b"temporary output")
    deleted = client.delete(
        f"/api/v1/jobs/{job_id}",
        headers={"Origin": "http://testserver"},
    )
    assert deleted.status_code == 204
    assert not file_path.exists()
    assert client.get(f"/api/v1/jobs/{job_id}").status_code == 404

    async def get_audit_actions():
        async with app.state.test_sessions() as session:
            result = await session.scalars(select(AuditLog.action))
            return list(result)

    actions = asyncio.run(get_audit_actions())
    assert f"job.cancelled:{job_id}" in actions
    assert f"job.deleted:{job_id}" in actions


def test_job_event_stream_releases_database_sessions_between_polls(client, monkeypatch):
    register(client, "events@example.com")
    response = client.post(
        "/api/v1/jobs",
        headers={"Origin": "http://testserver"},
        json={
            "url": "https://media.example.test/video.mp4",
            "output_format": "mp4",
            "authorized": True,
        },
    )
    job_id = UUID(response.json()["id"])
    base_sessions = app.state.test_sessions
    active_sessions = 0

    class TrackedSessionContext:
        def __init__(self):
            self.session = base_sessions()

        async def __aenter__(self):
            nonlocal active_sessions
            active_sessions += 1
            return await self.session.__aenter__()

        async def __aexit__(self, exc_type, exc_value, traceback):
            nonlocal active_sessions
            try:
                return await self.session.__aexit__(exc_type, exc_value, traceback)
            finally:
                active_sessions -= 1

    class TrackedSessionFactory:
        def __call__(self):
            return TrackedSessionContext()

    async def between_polls(_delay):
        assert active_sessions == 0
        async with base_sessions() as session:
            job = await session.get(Job, job_id)
            job.status = "completed"
            await session.commit()

    from app import main as main_module

    monkeypatch.setattr(main_module, "asyncio", SimpleNamespace(sleep=between_polls))
    app.state.test_sessions = TrackedSessionFactory()
    try:
        events = client.get(f"/api/v1/jobs/{job_id}/events")
    finally:
        app.state.test_sessions = base_sessions

    assert events.status_code == 200
    assert events.text.count("event: job") == 2
    assert active_sessions == 0


def test_file_download_rejects_traversal_and_sets_private_cache_headers(client):
    register(client, "file-owner@example.com")
    created = client.post(
        "/api/v1/jobs",
        headers={"Origin": "http://testserver"},
        json={
            "url": "https://media.example.test/video.mp4",
            "output_format": "mp4",
            "authorized": True,
        },
    )
    assert created.status_code == 202
    job_id = created.json()["id"]
    media_root: Path = app.state.test_media_root
    output = media_root / f"{job_id}.mp4"
    output.write_bytes(b"valid media")

    async def set_output_path(path: str):
        async with app.state.test_sessions() as session:
            job = await session.get(Job, UUID(job_id))
            job.status = "completed"
            job.output_path = path
            await session.commit()

    asyncio.run(set_output_path(output.name))
    response = client.get(f"/api/v1/jobs/{job_id}/file")
    assert response.status_code == 200
    assert response.content == b"valid media"
    assert "private" in response.headers["cache-control"]
    assert "no-store" in response.headers["cache-control"]

    outside = media_root.parent / "keep.txt"
    outside.write_text("keep")
    asyncio.run(set_output_path("../keep.txt"))
    assert client.get(f"/api/v1/jobs/{job_id}/file").status_code == 404
    assert outside.read_text() == "keep"


def test_upload_creates_private_conversion_job_and_ignores_client_filename(client):
    register(client, "upload-owner@example.com")
    media = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 64
    missing_consent = client.post(
        "/api/v1/uploads",
        headers={"Origin": "http://testserver"},
        data={"output_format": "mp4"},
        files={"file": ("media.mp4", media, "video/mp4")},
    )
    assert missing_consent.status_code == 422

    response = client.post(
        "/api/v1/uploads",
        headers={"Origin": "http://testserver"},
        data={"output_format": "mp4", "authorized": "true"},
        files={"file": ("../../outside.html", media, "text/html")},
    )

    assert response.status_code == 202
    job = response.json()
    assert job["provider"] == "upload"
    assert job["status"] == "conversion_pending"
    assert job["output_format"] == "mp4"
    source = app.state.test_media_root / f"{job['id']}.source"
    assert source.read_bytes() == media
    async def reserved_bytes():
        async with app.state.test_sessions() as session:
            record = await session.get(Job, UUID(job["id"]))
            return record.storage_reserved_bytes

    assert asyncio.run(reserved_bytes()) == len(media)
    assert not (app.state.test_media_root.parent / "outside.html").exists()

    async def mark_upload_failed():
        async with app.state.test_sessions() as session:
            record = await session.get(Job, UUID(job["id"]))
            record.status = "failed"
            await session.commit()

    asyncio.run(mark_upload_failed())
    source.unlink()
    retry = client.post(
        f"/api/v1/jobs/{job['id']}/retry",
        headers={"Origin": "http://testserver"},
    )
    assert retry.status_code == 409
    source.write_bytes(media)
    retry_with_source = client.post(
        f"/api/v1/jobs/{job['id']}/retry",
        headers={"Origin": "http://testserver"},
    )
    assert retry_with_source.status_code == 202
    assert retry_with_source.json()["status"] == "conversion_pending"


def test_upload_rejects_unknown_signatures_and_oversized_content(client, monkeypatch):
    register(client, "upload-limits@example.com")
    headers = {"Origin": "http://testserver"}
    invalid = client.post(
        "/api/v1/uploads",
        headers=headers,
        data={"output_format": "original", "authorized": "true"},
        files={"file": ("media.mp4", b"<!doctype html>", "video/mp4")},
    )
    assert invalid.status_code == 415
    assert client.get("/api/v1/jobs").json() == []

    from app.settings import get_settings

    monkeypatch.setenv("MAX_UPLOAD_BYTES", "32")
    get_settings.cache_clear()
    oversized = client.post(
        "/api/v1/uploads",
        headers=headers,
        data={"output_format": "original", "authorized": "true"},
        files={"file": ("media.mp4", b"\x00\x00\x00\x18ftypisom" + b"x" * 64, "video/mp4")},
    )
    assert oversized.status_code == 413
    assert client.get("/api/v1/jobs").json() == []


def test_upload_accepts_subtitles_and_rejects_mismatched_output_format(client):
    register(client, "subtitle-upload@example.com")
    headers = {"Origin": "http://testserver"}
    subtitle = b"1\n00:00:01,000 --> 00:00:02,000\nA caption\n"

    invalid = client.post(
        "/api/v1/uploads",
        headers=headers,
        data={"output_format": "mp4", "authorized": "true"},
        files={"file": ("captions.srt", subtitle, "application/octet-stream")},
    )
    assert invalid.status_code == 422
    assert client.get("/api/v1/jobs").json() == []

    uploaded = client.post(
        "/api/v1/uploads",
        headers=headers,
        data={"output_format": "vtt", "authorized": "true"},
        files={"file": ("../../captions.srt", subtitle, "video/mp4")},
    )
    assert uploaded.status_code == 202
    job = uploaded.json()
    assert job["provider"] == "upload"
    assert job["status"] == "conversion_pending"
    assert (app.state.test_media_root / f"{job['id']}.source").read_bytes() == subtitle


def test_rate_limit_and_admin_authorization(client):
    register(client, "user@example.com")
    assert client.get("/api/v1/admin/health").status_code == 403

    client.cookies.clear()

    async def clear_rate_limits():
        async with app.state.test_sessions() as session:
            await session.execute(delete(RateLimitBucket))
            await session.commit()

    asyncio.run(clear_rate_limits())
    for attempt in range(10):
        response = client.get("/api/v1/auth/me")
        assert response.status_code == 401, attempt
    assert client.get("/api/v1/auth/me").status_code == 429


def test_rate_limit_is_shared_across_api_clients(client):
    async def clear_rate_limits():
        async with app.state.test_sessions() as session:
            await session.execute(delete(RateLimitBucket))
            await session.commit()

    asyncio.run(clear_rate_limits())
    with TestClient(app) as second_client:
        for _ in range(6):
            assert client.get("/api/v1/auth/me").status_code == 401
        for _ in range(4):
            assert second_client.get("/api/v1/auth/me").status_code == 401
        assert second_client.get("/api/v1/auth/me").status_code == 429


def test_admin_two_factor_is_optional_until_enabled_and_required_after(client):
    register(client, "admin@example.com")

    async def promote_user():
        async with app.state.test_sessions() as session:
            user = await session.scalar(select(User).where(User.email == "admin@example.com"))
            user.is_admin = True
            await session.commit()

    asyncio.run(promote_user())
    setup = client.post(
        "/api/v1/admin/2fa/setup",
        headers={"Origin": "http://testserver"},
    )
    assert setup.status_code == 200
    code = pyotp.TOTP(setup.json()["secret"]).now()
    confirmed = client.post(
        "/api/v1/admin/2fa/confirm",
        headers={"Origin": "http://testserver"},
        json={"code": code},
    )
    assert confirmed.status_code == 204

    client.post(
        "/api/v1/auth/logout",
        headers={"Origin": "http://testserver"},
    )
    client.cookies.clear()
    login_without_code = client.post(
        "/api/v1/auth/login",
        headers={"Origin": "http://testserver"},
        json={"email": "admin@example.com", "password": "a secure password 123"},
    )
    assert login_without_code.status_code == 401
    login_with_code = client.post(
        "/api/v1/auth/login",
        headers={"Origin": "http://testserver"},
        json={
            "email": "admin@example.com",
            "password": "a secure password 123",
            "totp_code": pyotp.TOTP(setup.json()["secret"]).now(),
        },
    )
    assert login_with_code.status_code == 200


def test_admin_can_manage_user_limits_and_suspend_accounts(client):
    register(client, "admin-manager@example.com")
    with TestClient(app) as target_client:
        register(target_client, "managed-user@example.com")

        async def promote_admin():
            async with app.state.test_sessions() as session:
                admin = await session.scalar(select(User).where(User.email == "admin-manager@example.com"))
                target = await session.scalar(select(User).where(User.email == "managed-user@example.com"))
                admin.is_admin = True
                await session.commit()
                return admin.id, target.id

        admin_id, target_id = (str(value) for value in asyncio.run(promote_admin()))
        listed = client.get("/api/v1/admin/users?search=managed-user")
        assert listed.status_code == 200
        assert [entry["email"] for entry in listed.json()] == ["managed-user@example.com"]

        updated = client.patch(
            f"/api/v1/admin/users/{target_id}",
            headers={"Origin": "http://testserver"},
            json={"daily_job_limit": 5, "storage_quota_bytes": 1_048_576},
        )
        assert updated.status_code == 200
        assert updated.json()["daily_job_limit"] == 5
        assert updated.json()["storage_quota_bytes"] == 1_048_576

        self_suspend = client.patch(
            f"/api/v1/admin/users/{admin_id}",
            headers={"Origin": "http://testserver"},
            json={"suspended": True},
        )
        assert self_suspend.status_code == 409

        suspended = client.patch(
            f"/api/v1/admin/users/{target_id}",
            headers={"Origin": "http://testserver"},
            json={"suspended": True},
        )
        assert suspended.status_code == 200
        assert target_client.get("/api/v1/auth/me").status_code == 401
        assert client.get("/api/v1/admin/audit-logs").status_code == 200

    with TestClient(app) as non_admin:
        register(non_admin, "another-user@example.com")
        assert non_admin.get("/api/v1/admin/users").status_code == 403
        assert non_admin.get("/api/v1/admin/audit-logs").status_code == 403


def test_job_creation_requires_consent_and_enforces_active_limit(client):
    register(client, "queue@example.com")
    headers = {"Origin": "http://testserver"}
    payload = {
        "url": "https://media.example.test/video.mp4",
        "output_format": "mp4",
        "authorized": True,
    }
    no_consent = {**payload, "authorized": False}
    assert client.post("/api/v1/jobs", headers=headers, json=no_consent).status_code == 400
    assert client.post("/api/v1/jobs", headers=headers, json=payload).status_code == 202
    assert client.post("/api/v1/jobs", headers=headers, json=payload).status_code == 202
    assert client.post("/api/v1/jobs", headers=headers, json=payload).status_code == 429


def test_storage_quota_rejects_new_jobs(client):
    register(client, "quota@example.com")

    async def set_quota():
        async with app.state.test_sessions() as session:
            user = await session.scalar(select(User).where(User.email == "quota@example.com"))
            user.storage_quota_bytes = 0
            await session.commit()

    asyncio.run(set_quota())
    response = client.post(
        "/api/v1/jobs",
        headers={"Origin": "http://testserver"},
        json={
            "url": "https://media.example.test/video.mp4",
            "output_format": "mp4",
            "authorized": True,
        },
    )
    assert response.status_code == 429


def test_in_flight_uploads_reserve_storage_quota(client):
    register(client, "quota-reservation@example.com")

    async def set_quota():
        async with app.state.test_sessions() as session:
            user = await session.scalar(
                select(User).where(User.email == "quota-reservation@example.com")
            )
            user.storage_quota_bytes = 80
            await session.commit()

    asyncio.run(set_quota())
    headers = {"Origin": "http://testserver"}
    media = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 64
    first = client.post(
        "/api/v1/uploads",
        headers=headers,
        data={"output_format": "original", "authorized": "true"},
        files={"file": ("media.mp4", media, "video/mp4")},
    )
    assert first.status_code == 202
    second = client.post(
        "/api/v1/uploads",
        headers=headers,
        data={"output_format": "original", "authorized": "true"},
        files={"file": ("media.mp4", media, "video/mp4")},
    )
    assert second.status_code == 429
    assert len(client.get("/api/v1/jobs").json()) == 1


def test_worker_recovers_stale_jobs_and_stops_after_retry_budget(client, monkeypatch):
    register(client, "worker@example.com")

    async def create_stale_job(attempt_count):
        async with app.state.test_sessions() as session:
            user = await session.scalar(select(User).where(User.email == "worker@example.com"))
            job = Job(
                user_id=user.id,
                source_url="https://media.example.test/video.mp4",
                output_format="mp4",
                status="downloading",
                attempt_count=attempt_count,
                updated_at=utcnow() - timedelta(hours=1),
            )
            session.add(job)
            await session.commit()
            return job.id

    from app.workers import common
    from types import SimpleNamespace

    monkeypatch.setattr(common, "SessionLocal", app.state.test_sessions)
    monkeypatch.setattr(
        common,
        "get_settings",
        lambda: SimpleNamespace(
            job_timeout_seconds=10,
            media_root=str(app.state.test_media_root),
        ),
    )
    stale_id = asyncio.run(create_stale_job(1))
    recovered = asyncio.run(common.claim("download"))
    assert recovered.id == stale_id
    assert recovered.status == "downloading"
    assert recovered.attempt_count == 2

    exhausted_id = asyncio.run(create_stale_job(3))
    media_root = app.state.test_media_root
    (media_root / f"{exhausted_id}.source").write_bytes(b"stale source")
    (media_root / f"{exhausted_id}.part").write_bytes(b"stale partial")
    assert asyncio.run(common.claim("download")) is None

    async def load_job(job_id):
        async with app.state.test_sessions() as session:
            return await session.get(Job, job_id)

    exhausted = asyncio.run(load_job(exhausted_id))
    assert exhausted.status == "failed"
    assert exhausted.error_code == "worker_unavailable"
    assert not (media_root / f"{exhausted_id}.source").exists()
    assert not (media_root / f"{exhausted_id}.part").exists()


def test_path_traversal_output_is_not_removed(tmp_path):
    job_id = "00000000-0000-0000-0000-000000000001"
    outside = tmp_path / "keep.txt"
    outside.write_text("keep")
    media = tmp_path / "media"
    media.mkdir()
    remove_job_files(media, UUID(job_id), str(outside))
    assert outside.read_text() == "keep"
