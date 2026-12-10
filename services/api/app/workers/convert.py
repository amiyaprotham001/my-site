import asyncio
import logging
import shutil
import time
from datetime import timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import Job, User, utcnow
from app.storage import remove_job_files
from app.settings import get_settings
from app.subtitles import convert_subtitle
from app.workers.common import claim, job_is_cancelled, mark_failed, update_progress, worker_heartbeat

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("conversion-worker")

OUTPUTS = {
    "mp4": (".mp4", ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-movflags", "+faststart"]),
    "webm": (".webm", ["-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "5", "-c:a", "libopus"]),
    "mkv": (".mkv", ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac"]),
    "mp3": (".mp3", ["-vn", "-c:a", "libmp3lame", "-b:a", "192k"]),
    "m4a": (".m4a", ["-vn", "-c:a", "aac", "-b:a", "192k"]),
    "wav": (".wav", ["-vn", "-c:a", "pcm_s16le"]),
    "flac": (".flac", ["-vn", "-c:a", "flac"]),
    "opus": (".opus", ["-vn", "-c:a", "libopus", "-b:a", "128k"]),
    "subtitle_srt": (".srt", ["-map", "0:s:0", "-c:s", "srt"]),
    "subtitle_vtt": (".vtt", ["-map", "0:s:0", "-c:s", "webvtt"]),
    "thumb_jpg": (
        ".jpg",
        ["-map", "0:v:0", "-frames:v", "1", "-vf", "thumbnail,scale='min(1280,iw)':-2", "-c:v", "mjpeg", "-an"],
    ),
    "thumb_png": (
        ".png",
        ["-map", "0:v:0", "-frames:v", "1", "-vf", "thumbnail,scale='min(1280,iw)':-2", "-c:v", "png", "-an"],
    ),
}
ORIGINAL_EXTENSIONS = {"mp4", "webm", "mp3", "m4a", "flac", "wav", "ogg"}


async def run_process(job_id: UUID, *args: str, timeout: int, duration: float) -> None:
    process = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    started = time.monotonic()
    latest_progress = 80.0
    if process.stdout is None:
        raise ValueError("media_process_failed")
    try:
        while process.returncode is None:
            try:
                line = await asyncio.wait_for(process.stdout.readline(), timeout=1)
            except TimeoutError:
                line = b""
            if line.startswith(b"out_time_ms="):
                try:
                    seconds = int(line.partition(b"=")[2]) / 1_000_000
                except ValueError:
                    seconds = 0
                progress = min(99.0, 80.0 + (seconds / duration * 19.0))
                if progress >= latest_progress + 1:
                    if not await update_progress(job_id, progress, "converting"):
                        process.terminate()
                        await process.wait()
                        raise asyncio.CancelledError
                    latest_progress = progress
            if await job_is_cancelled(job_id):
                process.terminate()
                await process.wait()
                raise asyncio.CancelledError
            if time.monotonic() - started > timeout:
                process.kill()
                await process.wait()
                raise TimeoutError
            if not line and process.stdout.at_eof():
                await process.wait()
                break
    except asyncio.CancelledError:
        process.kill()
        await process.wait()
        raise
    if process.returncode != 0:
        raise ValueError("media_process_failed")


async def ffprobe_duration(source: Path, job_id: UUID, timeout: int) -> float:
    process = await asyncio.create_subprocess_exec(
        "ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
        "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1",
        str(source),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    started = time.monotonic()
    try:
        while process.returncode is None:
            try:
                await asyncio.wait_for(process.wait(), timeout=1)
            except TimeoutError:
                if await job_is_cancelled(job_id):
                    process.terminate()
                    await process.wait()
                    raise asyncio.CancelledError
                if time.monotonic() - started > timeout:
                    process.kill()
                    await process.wait()
                    raise TimeoutError
    except asyncio.CancelledError:
        process.kill()
        await process.wait()
        raise
    if process.returncode != 0 or process.stdout is None:
        raise ValueError("media_probe_failed")
    raw_duration = await process.stdout.read(128)
    try:
        duration = float(raw_duration)
    except ValueError as exc:
        raise ValueError("invalid_media_duration") from exc
    if duration <= 0 or duration > 7200:
        raise ValueError("duration_limit")
    return duration


async def ffprobe_output(output: Path, job_id: UUID, timeout: int) -> None:
    process = await asyncio.create_subprocess_exec(
        "ffprobe",
        "-v", "error",
        "-protocol_whitelist", "file,pipe",
        "-show_entries", "format=format_name",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(output),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    started = time.monotonic()
    try:
        while process.returncode is None:
            try:
                await asyncio.wait_for(process.wait(), timeout=1)
            except TimeoutError:
                if await job_is_cancelled(job_id):
                    process.terminate()
                    await process.wait()
                    raise asyncio.CancelledError
                if time.monotonic() - started > timeout:
                    process.kill()
                    await process.wait()
                    raise TimeoutError
    except asyncio.CancelledError:
        process.kill()
        await process.wait()
        raise
    if process.returncode != 0 or process.stdout is None:
        raise ValueError("invalid_media_output")
    if not (await process.stdout.read(256)).strip():
        raise ValueError("invalid_media_output")


async def convert(job_id: UUID, output_format: str, source_extension: str) -> None:
    settings = get_settings()
    root = Path(settings.media_root).resolve()
    source = root / f"{job_id}.source"
    if not source.is_file() or source.parent != root:
        raise FileNotFoundError("source_missing")
    if source_extension in {"srt", "vtt"}:
        if output_format not in {"srt", "vtt"}:
            raise ValueError("unsupported_subtitle_format")
        extension = f".{output_format}"
        output = root / f"{job_id}{extension}"
        subtitle_data = await asyncio.to_thread(source.read_bytes)
        converted = await asyncio.to_thread(convert_subtitle, subtitle_data, source_extension, output_format)
        await asyncio.to_thread(output.write_bytes, converted)
        output.chmod(0o660)
    else:
        duration = await ffprobe_duration(source, job_id, settings.job_timeout_seconds)
        if output_format == "original":
            if source_extension not in ORIGINAL_EXTENSIONS:
                raise ValueError("unsupported_media")
            extension = f".{source_extension}"
            output = root / f"{job_id}{extension}"
            shutil.copyfile(source, output)
            output.chmod(0o660)
        else:
            if output_format in {"srt", "vtt"}:
                raise ValueError("unsupported_subtitle_format")
            if output_format not in OUTPUTS:
                raise ValueError("unsupported_format")
            extension, codec_args = OUTPUTS[output_format]
            output = root / f"{job_id}{extension}"
            args = [
                "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                "-progress", "pipe:1", "-nostats",
                "-protocol_whitelist", "file,pipe", "-threads", "2", "-i", str(source),
                "-map_metadata", "0", *codec_args, str(output),
            ]
            await run_process(
                job_id,
                *args,
                timeout=settings.job_timeout_seconds,
                duration=duration,
            )
            output.chmod(0o660)

    if await job_is_cancelled(job_id):
        output.unlink(missing_ok=True)
        return
    await ffprobe_output(output, job_id, settings.job_timeout_seconds)
    size = output.stat().st_size
    if size > settings.max_download_bytes:
        output.unlink(missing_ok=True)
        raise ValueError("size_limit")
    async with SessionLocal() as db:
        job = await db.get(Job, job_id)
        if job is None or job.status == "cancelled":
            output.unlink(missing_ok=True)
            return
        user = await db.scalar(select(User).where(User.id == job.user_id).with_for_update())
        if user is None:
            output.unlink(missing_ok=True)
            return
        await db.refresh(job)
        if job.status == "cancelled":
            output.unlink(missing_ok=True)
            return
        storage_used = await db.scalar(
            select(func.coalesce(func.sum(Job.output_bytes), 0)).where(
                Job.user_id == job.user_id,
                Job.status == "completed",
                Job.file_expired.is_(False),
            )
        )
        other_reservations = await db.scalar(
            select(func.coalesce(func.sum(Job.storage_reserved_bytes), 0)).where(
                Job.user_id == job.user_id,
                Job.id != job.id,
            )
        )
        if storage_used + other_reservations + size > user.storage_quota_bytes:
            output.unlink(missing_ok=True)
            job.status = "failed"
            job.error_code = "storage_quota_exceeded"
            job.progress = 0
            job.storage_reserved_bytes = 0
            job.updated_at = utcnow()
            await db.commit()
            return
        job.status = "completed"
        job.progress = 100
        job.storage_reserved_bytes = 0
        job.output_path = output.name
        job.output_bytes = size
        job.completed_at = utcnow()
        job.file_expires_at = utcnow() + timedelta(hours=settings.media_retention_hours)
        job.updated_at = utcnow()
        await db.commit()
    try:
        source.unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not remove source media for completed job %s", job_id, exc_info=True)


async def cleanup_expired() -> None:
    settings = get_settings()
    now = utcnow()
    async with SessionLocal() as db:
        jobs = await db.scalars(
            select(Job).where(
                Job.status == "completed",
                Job.file_expired.is_(False),
                Job.file_expires_at < now,
            )
        )
        for job in jobs:
            root = Path(settings.media_root).resolve()
            remove_job_files(root, job.id, job.output_path)
            job.output_path = None
            job.file_expired = True
            job.updated_at = now
        await db.commit()


async def process_job(job: Job) -> None:
    try:
        async with asyncio.timeout(get_settings().job_timeout_seconds):
            await convert(job.id, job.output_format, job.source_extension or "")
    except asyncio.CancelledError:
        remove_job_files(Path(get_settings().media_root), job.id)
        logger.info("Conversion job %s cancelled", job.id)
    except TimeoutError:
        await mark_failed(job.id, "processing_timeout")
    except FileNotFoundError:
        await mark_failed(job.id, "storage_unavailable")
    except ValueError as exc:
        code = str(exc) if str(exc) in {
            "duration_limit",
            "size_limit",
            "unsupported_media",
            "unsupported_format",
            "unsupported_subtitle_format",
            "empty_subtitle",
            "invalid_subtitle",
            "invalid_subtitle_encoding",
        } else "conversion_failed"
        await mark_failed(job.id, code)
    except OSError:
        await mark_failed(job.id, "storage_unavailable")


async def main() -> None:
    logger.info("Conversion worker started")
    heartbeat = asyncio.create_task(worker_heartbeat("conversion"))
    try:
        while True:
            await cleanup_expired()
            job = await claim("convert")
            if job is None:
                await asyncio.sleep(2)
                continue
            await process_job(job)
    finally:
        heartbeat.cancel()
        await asyncio.gather(heartbeat, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main())
