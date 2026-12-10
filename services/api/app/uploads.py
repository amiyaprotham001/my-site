import asyncio
import os
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import AuditLog, Job, User, utcnow
from app.quotas import enforce_job_creation_limits, reserve_job_storage
from app.schemas import JobView, OutputFormat
from app.security import current_user
from app.settings import get_settings
from app.storage import remove_job_files
from app.subtitles import detect_subtitle_extension
from app.workers.download import DownloadError, media_extension

router = APIRouter()
CHUNK_SIZE = 1024 * 1024
MAX_SUBTITLE_BYTES = 10 * 1024 * 1024


@router.post("/api/v1/uploads", response_model=JobView, status_code=202)
async def upload_media(
    file: Annotated[UploadFile, File()],
    authorized: Annotated[bool, Form()],
    output_format: Annotated[OutputFormat, Form()] = "original",
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    if not authorized:
        raise HTTPException(status_code=400, detail="Confirm you own the media or are authorized to process it")

    settings = get_settings()
    job_id = uuid4()
    job = Job(
        id=job_id,
        user_id=user.id,
        source_url="upload://local",
        provider="upload",
        output_format=output_format,
        status="uploading",
    )
    await enforce_job_creation_limits(db, user, settings)
    db.add(job)
    root = Path(settings.media_root).resolve()
    part_path = root / f"{job_id}.part"
    source_path = root / f"{job_id}.source"
    complete = False

    try:
        await db.commit()
        await db.refresh(job)
        root.mkdir(parents=True, exist_ok=True)
        first_chunk = await file.read(CHUNK_SIZE)
        if not first_chunk:
            raise HTTPException(status_code=422, detail="The uploaded file is empty")
        try:
            extension = media_extension(first_chunk[:32])
        except DownloadError as exc:
            extension = detect_subtitle_extension(file.filename, first_chunk)
            if extension is None:
                raise HTTPException(status_code=415, detail="Unsupported media file content") from exc

        if extension in {"srt", "vtt"} and output_format not in {"srt", "vtt"}:
            raise HTTPException(status_code=422, detail="Subtitle uploads require an SRT or WebVTT output format")
        if extension not in {"srt", "vtt"} and output_format in {"srt", "vtt"}:
            raise HTTPException(status_code=422, detail="SRT and WebVTT output formats require a subtitle upload")

        total_bytes = len(first_chunk)
        upload_limit = min(settings.max_upload_bytes, MAX_SUBTITLE_BYTES) if extension in {"srt", "vtt"} else settings.max_upload_bytes
        if total_bytes > upload_limit:
            raise HTTPException(status_code=413, detail="Upload exceeds the configured size limit")
        if not await reserve_job_storage(db, job, total_bytes):
            raise HTTPException(status_code=429, detail="Storage quota reached")

        with part_path.open("xb") as target:
            await asyncio.to_thread(target.write, first_chunk)
            while chunk := await file.read(CHUNK_SIZE):
                total_bytes += len(chunk)
                if total_bytes > upload_limit:
                    raise HTTPException(status_code=413, detail="Upload exceeds the configured size limit")
                if not await reserve_job_storage(db, job, len(chunk)):
                    raise HTTPException(status_code=429, detail="Storage quota reached")
                await asyncio.to_thread(target.write, chunk)
            await asyncio.to_thread(target.flush)
            await asyncio.to_thread(os.fsync, target.fileno())

        os.replace(part_path, source_path)
        job.source_bytes = total_bytes
        job.source_extension = extension
        job.status = "conversion_pending"
        job.updated_at = utcnow()
        db.add(AuditLog(actor_id=user.id, action=f"upload.completed:{job.id}"))
        await db.commit()
        await db.refresh(job)
        complete = True
        return job
    finally:
        await file.close()
        if not complete:
            await db.rollback()
            remove_job_files(root, job_id)
            await db.execute(delete(Job).where(Job.id == job_id))
            await db.commit()
