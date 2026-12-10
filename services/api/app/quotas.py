from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Job, User

ACTIVE_JOB_STATUSES = (
    "uploading",
    "pending",
    "downloading",
    "conversion_pending",
    "converting",
)


async def enforce_job_creation_limits(db: AsyncSession, user: User, settings) -> None:
    locked_user = await db.scalar(
        select(User)
        .where(User.id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if locked_user is None:
        raise HTTPException(status_code=401, detail="Authentication required")

    active = await db.scalar(
        select(func.count()).select_from(Job).where(
            Job.user_id == locked_user.id,
            Job.status.in_(ACTIVE_JOB_STATUSES),
        )
    )
    if active >= settings.max_active_jobs_per_user:
        raise HTTPException(status_code=429, detail="Active job limit reached")

    now = datetime.now(timezone.utc)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    daily_count = await db.scalar(
        select(func.count()).select_from(Job).where(
            Job.user_id == locked_user.id,
            Job.created_at >= day_start,
        )
    )
    if daily_count >= min(settings.daily_jobs_per_user, locked_user.daily_job_limit):
        raise HTTPException(status_code=429, detail="Daily processing quota reached")

    stored_bytes = await db.scalar(
        select(func.coalesce(func.sum(Job.output_bytes), 0)).where(
            Job.user_id == locked_user.id,
            Job.status == "completed",
            Job.file_expired.is_(False),
        )
    )
    reserved_bytes = await db.scalar(
        select(func.coalesce(func.sum(Job.storage_reserved_bytes), 0)).where(
            Job.user_id == locked_user.id,
        )
    )
    if stored_bytes + reserved_bytes >= locked_user.storage_quota_bytes:
        raise HTTPException(
            status_code=429,
            detail="Storage quota reached; remove or wait for existing files to expire",
        )


async def reserve_job_storage(
    db: AsyncSession,
    job: Job,
    additional_bytes: int,
    *,
    allow_failed: bool = False,
) -> bool:
    if additional_bytes <= 0:
        return True

    user = await db.scalar(
        select(User)
        .where(User.id == job.user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if user is None:
        return False
    await db.refresh(job)
    if job.status in {"cancelled", "completed"} or (
        job.status == "failed" and not allow_failed
    ):
        return False

    stored_bytes = await db.scalar(
        select(func.coalesce(func.sum(Job.output_bytes), 0)).where(
            Job.user_id == job.user_id,
            Job.status == "completed",
            Job.file_expired.is_(False),
        )
    )
    reserved_bytes = await db.scalar(
        select(func.coalesce(func.sum(Job.storage_reserved_bytes), 0)).where(
            Job.user_id == job.user_id,
        )
    )
    if stored_bytes + reserved_bytes + additional_bytes > user.storage_quota_bytes:
        return False

    job.storage_reserved_bytes += additional_bytes
    await db.commit()
    return True
