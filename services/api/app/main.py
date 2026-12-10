import asyncio
import hmac
import ipaddress
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
import pyotp
from sqlalchemy import case, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.middleware.base import BaseHTTPMiddleware

from app.database import SessionLocal, get_db
from app.middleware import RequestBodyLimitMiddleware
from app.models import AuditLog, Job, RateLimitBucket, Session, User, utcnow
from app.providers import provider_catalog, validate_direct_url
from app.quotas import (
    ACTIVE_JOB_STATUSES,
    enforce_job_creation_limits,
    reserve_job_storage,
)
from app.schemas import (
    AdminAuditLogView,
    AdminUserUpdate,
    AdminUserView,
    CreateJob,
    Credentials,
    JobView,
    PasswordChange,
    TotpCode,
    UserView,
)
from app.storage import remove_job_files
from app.uploads import router as uploads_router
from app.security import (
    SESSION_COOKIE,
    admin_user,
    create_session,
    current_user,
    current_user_for_stream,
    hash_password,
    hash_token,
    encrypt_totp_secret,
    verify_password,
    verify_totp,
)
from app.settings import get_settings

app = FastAPI(title="Open Media Hub API", version="0.1.0", docs_url="/api/docs")


async def consume_rate_limit(request: Request, limit: int) -> bool:
    client_host = request.client.host if request.client else "unknown"
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        candidate = forwarded_for.rsplit(",", 1)[-1].strip()
        try:
            client_host = ipaddress.ip_address(candidate).compressed
        except ValueError:
            pass

    category = "auth" if request.url.path.startswith("/api/v1/auth/") else "api"
    bucket_key = f"{client_host}:{category}"
    now = int(time.time())
    window_start = now // 60 * 60
    factory = getattr(request.app.state, "test_sessions", SessionLocal)
    async with factory() as db:
        dialect = db.get_bind().dialect.name
        if dialect == "postgresql":
            insert = postgresql_insert
        elif dialect == "sqlite":
            insert = sqlite_insert
        else:
            raise RuntimeError(f"Unsupported rate-limit database dialect: {dialect}")

        statement = insert(RateLimitBucket).values(
            bucket_key=bucket_key,
            window_start=window_start,
            request_count=1,
            previous_count=0,
        )
        statement = statement.on_conflict_do_update(
            index_elements=[RateLimitBucket.bucket_key],
            set_={
                "window_start": window_start,
                "request_count": case(
                    (
                        RateLimitBucket.window_start == window_start,
                        RateLimitBucket.request_count + 1,
                    ),
                    else_=1,
                ),
                "previous_count": case(
                    (
                        RateLimitBucket.window_start == window_start,
                        RateLimitBucket.previous_count,
                    ),
                    (
                        RateLimitBucket.window_start == window_start - 60,
                        RateLimitBucket.request_count,
                    ),
                    else_=0,
                ),
            },
        ).returning(
            RateLimitBucket.window_start,
            RateLimitBucket.request_count,
            RateLimitBucket.previous_count,
        )
        current_start, current_count, previous_count = (await db.execute(statement)).one()

        if getattr(request.app.state, "rate_limit_cleanup_window", None) != window_start:
            await db.execute(
                delete(RateLimitBucket).where(
                    RateLimitBucket.window_start < window_start - 600
                )
            )
            request.app.state.rate_limit_cleanup_window = window_start
        await db.commit()
    weighted_count = previous_count * (60 - (now - current_start)) / 60 + current_count
    return weighted_count <= limit


class RequestSecurityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin", "").rstrip("/")
            allowed = get_settings().public_origin.rstrip("/")
            if not origin or not hmac.compare_digest(origin, allowed):
                return JSONResponse(status_code=403, content={"detail": "Request origin rejected"})

        limit = 10 if request.url.path.startswith("/api/v1/auth/") else 120
        if not await consume_rate_limit(request, limit):
            return JSONResponse(status_code=429, content={"detail": "Too many requests"})
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; base-uri 'self'; frame-ancestors 'none'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'",
        )
        return response


app.add_middleware(RequestSecurityMiddleware)
app.add_middleware(RequestBodyLimitMiddleware)
app.include_router(uploads_router)


@app.get("/health")
async def health(db: AsyncSession = Depends(get_db)):
    await db.execute(select(1))
    return {"status": "ok"}


@app.get("/api/v1/providers")
async def providers():
    return {"providers": provider_catalog()}


@app.post("/api/v1/auth/register", response_model=UserView, status_code=201)
async def register(
    payload: Credentials,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    settings = get_settings()
    if not settings.invite_code or not payload.invite_code or not hmac.compare_digest(
        settings.invite_code, payload.invite_code
    ):
        raise HTTPException(status_code=403, detail="Registration is invite-only")

    email = str(payload.email).lower()
    existing = await db.scalar(select(User.id).where(User.email == email))
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists")

    user = User(email=email, password_hash=hash_password(payload.password))
    db.add(user)
    await db.flush()
    db.add(AuditLog(actor_id=user.id, action="account.registered"))
    await db.commit()
    await create_session(user, db, response)
    return user


@app.post("/api/v1/auth/login", response_model=UserView)
async def login(
    payload: Credentials,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    user = await db.scalar(select(User).where(User.email == str(payload.email).lower()))
    if user is None or user.suspended or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if user.totp_secret_encrypted and not verify_totp(user.totp_secret_encrypted, payload.totp_code):
        raise HTTPException(status_code=401, detail="Invalid email, password, or authenticator code")
    await create_session(user, db, response)
    return user


@app.post("/api/v1/auth/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await db.execute(
            update(Session)
            .where(Session.user_id == user.id, Session.token_hash == hash_token(token))
            .values(revoked_at=utcnow())
        )
        await db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=get_settings().cookie_secure, samesite="lax")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@app.get("/api/v1/auth/me", response_model=UserView)
async def me(user: User = Depends(current_user)):
    return user


@app.post("/api/v1/auth/change-password", status_code=204)
async def change_password(
    payload: PasswordChange,
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    await db.execute(
        update(Session).where(Session.user_id == user.id).values(revoked_at=utcnow())
    )
    db.add(AuditLog(actor_id=user.id, action="account.password_changed"))
    await db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=get_settings().cookie_secure, samesite="lax")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@app.delete("/api/v1/users/me", status_code=204)
async def delete_account(
    response: Response,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    root = Path(get_settings().media_root).resolve()
    jobs = await db.scalars(select(Job).where(Job.user_id == user.id))
    for job in jobs:
        remove_job_files(root, job.id, job.output_path)
    db.add(AuditLog(actor_id=user.id, action="account.deleted"))
    await db.delete(user)
    await db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=get_settings().cookie_secure, samesite="lax")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@app.post("/api/v1/jobs", response_model=JobView, status_code=202)
async def create_job(
    payload: CreateJob,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    if not payload.authorized:
        raise HTTPException(status_code=400, detail="Confirm you own the media or are authorized to download it")
    if payload.output_format in {"srt", "vtt"}:
        raise HTTPException(status_code=422, detail="Subtitle conversion is available for uploaded subtitle files")
    validate_direct_url(payload.url, get_settings().direct_hosts)

    await enforce_job_creation_limits(db, user, get_settings())

    job = Job(user_id=user.id, source_url=payload.url, provider="direct", output_format=payload.output_format)
    db.add(job)
    await db.flush()
    db.add(AuditLog(actor_id=user.id, action="job.created"))
    await db.commit()
    await db.refresh(job)
    return job


async def owned_job(job_id: UUID, user: User, db: AsyncSession) -> Job:
    job = await db.scalar(select(Job).where(Job.id == job_id, Job.user_id == user.id))
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@app.get("/api/v1/jobs", response_model=list[JobView])
async def list_jobs(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.scalars(
        select(Job).where(Job.user_id == user.id).order_by(Job.created_at.desc()).limit(100)
    )
    return list(result)


@app.get("/api/v1/jobs/{job_id}", response_model=JobView)
async def get_job(
    job_id: UUID,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    return await owned_job(job_id, user, db)


@app.get("/api/v1/jobs/{job_id}/events")
async def job_events(
    job_id: UUID,
    request: Request,
    user: User = Depends(current_user_for_stream, scope="function"),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    await owned_job(job_id, user, db)

    async def stream():
        session_factory = getattr(request.app.state, "test_sessions", SessionLocal)
        last_payload = None
        for _ in range(600):
            async with session_factory() as stream_db:
                job = await stream_db.scalar(
                    select(Job).where(Job.id == job_id, Job.user_id == user.id)
                )
                if job is None:
                    payload = None
                    is_terminal = True
                else:
                    payload = JobView.model_validate(job).model_dump_json()
                    is_terminal = job.status in {"completed", "failed", "cancelled"}
            if payload is None:
                yield "event: error\ndata: {}\n\n"
                return
            if payload != last_payload:
                yield f"event: job\ndata: {payload}\n\n"
                last_payload = payload
            if is_terminal:
                return
            await asyncio.sleep(1)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.post("/api/v1/jobs/{job_id}/cancel", response_model=JobView)
async def cancel_job(
    job_id: UUID,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    job = await owned_job(job_id, user, db)
    locked_user_id = await db.scalar(
        select(User.id).where(User.id == user.id).with_for_update()
    )
    if locked_user_id is None:
        raise HTTPException(status_code=404, detail="Job not found")
    await db.refresh(job)
    if job.status not in {"pending", "downloading", "conversion_pending", "converting"}:
        raise HTTPException(status_code=409, detail="This job can no longer be cancelled")
    job.status = "cancelled"
    job.storage_reserved_bytes = 0
    job.updated_at = utcnow()
    remove_job_files(Path(get_settings().media_root), job.id, job.output_path)
    db.add(AuditLog(actor_id=user.id, action=f"job.cancelled:{job.id}"))
    await db.commit()
    await db.refresh(job)
    return job


@app.post("/api/v1/jobs/{job_id}/retry", response_model=JobView, status_code=202)
async def retry_job(
    job_id: UUID,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    job = await owned_job(job_id, user, db)
    if job.status != "failed" or job.attempt_count >= 3:
        raise HTTPException(status_code=409, detail="This job cannot be retried")
    if job.provider == "upload":
        root = Path(get_settings().media_root).resolve()
        source = (root / f"{job.id}.source").resolve()
        if source.parent != root or not source.is_file():
            raise HTTPException(status_code=409, detail="Uploaded source is no longer available; upload the file again")
        source_bytes = job.source_bytes or source.stat().st_size
        if job.storage_reserved_bytes < source_bytes and not await reserve_job_storage(
            db,
            job,
            source_bytes - job.storage_reserved_bytes,
            allow_failed=True,
        ):
            raise HTTPException(status_code=429, detail="Storage quota reached")
    else:
        job.storage_reserved_bytes = 0
    job.status = "conversion_pending" if job.provider == "upload" else "pending"
    job.progress = 0
    job.error_code = None
    job.output_path = None
    job.file_expired = False
    job.updated_at = utcnow()
    db.add(AuditLog(actor_id=user.id, action=f"job.retry:{job.id}"))
    await db.commit()
    await db.refresh(job)
    return job


@app.get("/api/v1/jobs/{job_id}/file")
async def download_file(
    job_id: UUID,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    job = await owned_job(job_id, user, db)
    if job.status != "completed" or job.file_expired or not job.output_path:
        raise HTTPException(status_code=404, detail="The media file is unavailable or has expired")

    root = Path(get_settings().media_root).resolve()
    path = (root / job.output_path).resolve()
    if path.parent != root or not path.is_file():
        raise HTTPException(status_code=404, detail="The media file is unavailable")
    return FileResponse(
        path,
        filename=f"media-{job.id}.{path.suffix.lstrip('.')}",
        media_type="application/octet-stream",
        headers={"Cache-Control": "private, no-store"},
    )


@app.delete("/api/v1/jobs/{job_id}", status_code=204)
async def delete_job(
    job_id: UUID,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    job = await owned_job(job_id, user, db)
    remove_job_files(Path(get_settings().media_root), job.id, job.output_path)
    db.add(AuditLog(actor_id=user.id, action=f"job.deleted:{job.id}"))
    await db.delete(job)
    await db.commit()
    return Response(status_code=204)


@app.get("/api/v1/admin/health")
async def admin_health(
    user: User = Depends(admin_user),
    db: AsyncSession = Depends(get_db),
):
    count = await db.scalar(
        select(func.count()).select_from(Job).where(Job.status.in_(ACTIVE_JOB_STATUSES))
    )
    return {
        "active_jobs": count,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "totp_enabled": bool(user.totp_secret_encrypted),
    }


@app.get("/api/v1/admin/users", response_model=list[AdminUserView])
async def admin_users(
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
    user: User = Depends(admin_user),
    db: AsyncSession = Depends(get_db),
):
    if not 1 <= limit <= 100 or offset < 0:
        raise HTTPException(status_code=422, detail="Invalid pagination")
    query = select(User).order_by(User.created_at.desc()).limit(limit).offset(offset)
    if search:
        query = query.where(User.email.ilike(f"%{search[:320]}%"))
    result = await db.scalars(query)
    return list(result)


@app.patch("/api/v1/admin/users/{user_id}", response_model=AdminUserView)
async def update_admin_user(
    user_id: UUID,
    payload: AdminUserUpdate,
    user: User = Depends(admin_user),
    db: AsyncSession = Depends(get_db),
):
    changes = payload.model_dump(exclude_unset=True)
    if not changes or any(value is None for value in changes.values()):
        raise HTTPException(status_code=422, detail="At least one account setting is required")
    target = await db.scalar(select(User).where(User.id == user_id).with_for_update())
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == user.id and changes.get("suspended") is True:
        raise HTTPException(status_code=409, detail="Administrators cannot suspend their own account")
    if target.is_admin and changes.get("suspended") is True:
        active_admins = await db.scalar(
            select(func.count()).select_from(User).where(
                User.is_admin.is_(True),
                User.suspended.is_(False),
            )
        )
        if active_admins <= 1:
            raise HTTPException(status_code=409, detail="The last active administrator cannot be suspended")
    for field, value in changes.items():
        setattr(target, field, value)
    db.add(AuditLog(actor_id=user.id, action=f"admin.user_updated:{target.id}"))
    await db.commit()
    await db.refresh(target)
    return target


@app.get("/api/v1/admin/audit-logs", response_model=list[AdminAuditLogView])
async def admin_audit_logs(
    limit: int = 100,
    offset: int = 0,
    user: User = Depends(admin_user),
    db: AsyncSession = Depends(get_db),
):
    if not 1 <= limit <= 200 or offset < 0:
        raise HTTPException(status_code=422, detail="Invalid pagination")
    result = await db.scalars(
        select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)
    )
    return list(result)


@app.post("/api/v1/admin/2fa/setup")
async def setup_admin_totp(
    user: User = Depends(admin_user),
    db: AsyncSession = Depends(get_db),
):
    secret = pyotp.random_base32()
    user.totp_pending_secret_encrypted = encrypt_totp_secret(secret)
    db.add(AuditLog(actor_id=user.id, action="admin.2fa_setup_started"))
    await db.commit()
    return {
        "secret": secret,
        "provisioning_uri": pyotp.TOTP(secret).provisioning_uri(
            name=user.email,
            issuer_name="Open Media Hub",
        ),
    }


@app.post("/api/v1/admin/2fa/confirm", status_code=204)
async def confirm_admin_totp(
    payload: TotpCode,
    user: User = Depends(admin_user),
    db: AsyncSession = Depends(get_db),
):
    if not user.totp_pending_secret_encrypted or not verify_totp(user.totp_pending_secret_encrypted, payload.code):
        raise HTTPException(status_code=400, detail="Authenticator code is invalid")
    user.totp_secret_encrypted = user.totp_pending_secret_encrypted
    user.totp_pending_secret_encrypted = None
    db.add(AuditLog(actor_id=user.id, action="admin.2fa_enabled"))
    await db.commit()
    return Response(status_code=204)


@app.post("/api/v1/admin/2fa/disable", status_code=204)
async def disable_admin_totp(
    payload: TotpCode,
    user: User = Depends(admin_user),
    db: AsyncSession = Depends(get_db),
):
    if not verify_totp(user.totp_secret_encrypted, payload.code):
        raise HTTPException(status_code=400, detail="Authenticator code is invalid")
    user.totp_secret_encrypted = None
    user.totp_pending_secret_encrypted = None
    db.add(AuditLog(actor_id=user.id, action="admin.2fa_disabled"))
    await db.commit()
    return Response(status_code=204)
