import asyncio
import ipaddress
import logging
import os
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from uuid import UUID

import aiohttp
from sqlalchemy import select

from app.database import SessionLocal
from app.models import Job, User, utcnow
from app.quotas import reserve_job_storage
from app.settings import get_settings
from app.workers.common import claim, job_is_cancelled, mark_failed, update_progress, worker_heartbeat

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("download-worker")
MAX_REDIRECTS = 5


class DownloadError(Exception):
    def __init__(self, code: str):
        self.code = code


def checked_url(url: str) -> tuple[str, str]:
    settings = get_settings()
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
        port = parts.port
    except ValueError as exc:
        raise DownloadError("source_rejected") from exc
    if (
        parts.scheme != "https"
        or not host
        or parts.username
        or parts.password
        or port not in (None, 443)
        or host not in settings.direct_hosts
    ):
        raise DownloadError("source_rejected")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise DownloadError("source_rejected")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise DownloadError("source_rejected") from exc
    return host, url


def media_extension(prefix: bytes) -> str:
    if len(prefix) >= 12 and prefix[4:8] == b"ftyp":
        if prefix[8:12] in {b"M4A ", b"M4B "}:
            return "m4a"
        return "mp4"
    if prefix.startswith(b"\x1a\x45\xdf\xa3"):
        return "webm"
    if prefix.startswith(b"ID3") or (len(prefix) > 1 and prefix[0] == 0xFF and prefix[1] & 0xE0 == 0xE0):
        return "mp3"
    if prefix.startswith(b"fLaC"):
        return "flac"
    if prefix.startswith(b"RIFF") and prefix[8:12] == b"WAVE":
        return "wav"
    if prefix.startswith(b"OggS"):
        return "ogg"
    raise DownloadError("unsupported_media")


async def fetch_media(job_id: UUID, url: str, part_path: Path) -> tuple[int, str]:
    settings = get_settings()
    current_url = url
    for redirect_number in range(MAX_REDIRECTS + 1):
        checked_url(current_url)
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=30)
        async with aiohttp.ClientSession(
            timeout=timeout,
            auto_decompress=False,
            trust_env=False,
            headers={"User-Agent": "OpenMediaHub/0.1 (+authorized media retrieval)"},
        ) as client:
            try:
                async with client.get(
                    current_url,
                    allow_redirects=False,
                    proxy="http://egress-proxy:3128",
                ) as response:
                    if response.status in {301, 302, 303, 307, 308}:
                        location = response.headers.get("Location")
                        if not location or redirect_number >= MAX_REDIRECTS:
                            raise DownloadError("source_unavailable")
                        current_url = urljoin(current_url, location)
                        continue
                    if response.status < 200 or response.status >= 300:
                        raise DownloadError("source_unavailable")
                    declared_size = response.content_length
                    if declared_size is not None and declared_size > settings.max_download_bytes:
                        raise DownloadError("size_limit")
                    written = 0
                    prefix = bytearray()
                    last_progress = 0
                    with part_path.open("wb") as target:
                        async for chunk in response.content.iter_chunked(1024 * 1024):
                            if await job_is_cancelled(job_id):
                                raise DownloadError("cancelled")
                            async with SessionLocal() as db:
                                job = await db.get(Job, job_id)
                                if job is None or not await reserve_job_storage(db, job, len(chunk)):
                                    raise DownloadError("storage_quota_exceeded")
                            written += len(chunk)
                            if written > settings.max_download_bytes:
                                raise DownloadError("size_limit")
                            if len(prefix) < 32:
                                prefix.extend(chunk[:32 - len(prefix)])
                            target.write(chunk)
                            if written - last_progress >= 1_048_576:
                                last_progress = written
                                if not await update_progress(job_id, min(80, written / settings.max_download_bytes * 80), "downloading"):
                                    raise DownloadError("cancelled")
                    extension = media_extension(bytes(prefix))
                    return written, extension
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as exc:
                raise DownloadError("source_unavailable") from exc
    raise DownloadError("source_unavailable")


async def process(job_id: UUID, url: str) -> None:
    settings = get_settings()
    root = Path(settings.media_root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    part_path = root / f"{job_id}.part"
    source_path = root / f"{job_id}.source"
    try:
        async with asyncio.timeout(settings.job_timeout_seconds):
            size, extension = await fetch_media(job_id, url, part_path)
        if await job_is_cancelled(job_id):
            raise DownloadError("cancelled")
        os.replace(part_path, source_path)
        async with SessionLocal() as db:
            job = await db.get(Job, job_id)
            if job is not None:
                user_id = await db.scalar(
                    select(User.id).where(User.id == job.user_id).with_for_update()
                )
                if user_id is None:
                    source_path.unlink(missing_ok=True)
                    return
                await db.refresh(job)
            if job and job.status != "cancelled":
                job.source_bytes = size
                job.source_extension = extension
                job.status = "conversion_pending"
                job.progress = 80
                job.updated_at = utcnow()
                await db.commit()
    except DownloadError as exc:
        part_path.unlink(missing_ok=True)
        source_path.unlink(missing_ok=True)
        if exc.code != "cancelled":
            logger.warning("Download job %s failed: %s", job_id, exc.code)
            await mark_failed(job_id, exc.code)
    except TimeoutError:
        part_path.unlink(missing_ok=True)
        source_path.unlink(missing_ok=True)
        await mark_failed(job_id, "processing_timeout")


async def main() -> None:
    logger.info("Download worker started")
    heartbeat = asyncio.create_task(worker_heartbeat("download"))
    try:
        while True:
            job = await claim("download")
            if job is None:
                await asyncio.sleep(2)
                continue
            await process(job.id, job.source_url)
    finally:
        heartbeat.cancel()
        await asyncio.gather(heartbeat, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main())
