import asyncio
from datetime import timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import select, update

from app.database import SessionLocal
from app.models import Job, User, utcnow
from app.storage import remove_job_files
from app.settings import get_settings


async def worker_heartbeat(stage: str, interval_seconds: int = 10) -> None:
    """Publish an event-loop liveness marker for the container health check."""
    root = Path(get_settings().media_root)
    root.mkdir(parents=True, exist_ok=True)
    marker = root / f".{stage}-worker-heartbeat"
    while True:
        marker.touch()
        await asyncio.sleep(interval_seconds)


async def claim(stage: str) -> Job | None:
    settings = get_settings()
    now = utcnow()
    active_status = "downloading" if stage == "download" else "converting"
    queued_status = "pending" if stage == "download" else "conversion_pending"
    async with SessionLocal() as db:
        async with db.begin():
            stale_before = now - timedelta(seconds=settings.job_timeout_seconds)
            exhausted_jobs = await db.scalars(
                select(Job)
                .where(
                    Job.status == active_status,
                    Job.updated_at < stale_before,
                    Job.attempt_count >= 3,
                )
                .with_for_update(skip_locked=True)
            )
            for exhausted_job in exhausted_jobs:
                remove_job_files(
                    Path(settings.media_root),
                    exhausted_job.id,
                    exhausted_job.output_path,
                )
                exhausted_job.output_path = None
                exhausted_job.status = "failed"
                exhausted_job.error_code = "worker_unavailable"
                exhausted_job.progress = 0
                exhausted_job.storage_reserved_bytes = 0
                exhausted_job.updated_at = now

            recoverable_jobs = await db.scalars(
                select(Job)
                .where(
                    Job.status == active_status,
                    Job.updated_at < stale_before,
                    Job.attempt_count < 3,
                )
                .with_for_update(skip_locked=True)
            )
            for recoverable_job in recoverable_jobs:
                if stage == "download":
                    root = Path(settings.media_root)
                    (root / f"{recoverable_job.id}.part").unlink(missing_ok=True)
                    (root / f"{recoverable_job.id}.source").unlink(missing_ok=True)
                    recoverable_job.source_bytes = None
                    recoverable_job.source_extension = None
                    recoverable_job.storage_reserved_bytes = 0
                recoverable_job.status = queued_status
                recoverable_job.progress = 0
                recoverable_job.error_code = "worker_recovered"
                recoverable_job.updated_at = now
            job = await db.scalar(
                select(Job)
                .where(Job.status == queued_status)
                .order_by(Job.created_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if job is None:
                return None
            job.status = active_status
            job.attempt_count += 1
            job.progress = 0
            job.error_code = None
            job.updated_at = now
            return job


async def job_is_cancelled(job_id: UUID) -> bool:
    async with SessionLocal() as db:
        status_value = await db.scalar(select(Job.status).where(Job.id == job_id))
        return status_value in {"cancelled", None}


async def update_progress(job_id: UUID, progress: float, stage: str) -> bool:
    async with SessionLocal() as db:
        result = await db.execute(
            update(Job)
            .where(
                Job.id == job_id,
                Job.status.notin_(("cancelled", "failed", "completed")),
            )
            .values(
                status=stage,
                progress=min(max(progress, 0), 99),
                updated_at=utcnow(),
            )
        )
        await db.commit()
        return result.rowcount == 1


async def mark_failed(job_id: UUID, code: str) -> None:
    async with SessionLocal() as db:
        job = await db.get(Job, job_id)
        if job is not None:
            user_id = await db.scalar(
                select(User.id).where(User.id == job.user_id).with_for_update()
            )
            if user_id is None:
                return
            await db.refresh(job)
        if job is not None and job.status != "cancelled":
            remove_job_files(
                Path(get_settings().media_root),
                job.id,
                job.output_path,
            )
            job.output_path = None
            job.storage_reserved_bytes = 0
            job.status = "failed"
            job.error_code = code
            job.progress = 0
            job.updated_at = utcnow()
            await db.commit()
