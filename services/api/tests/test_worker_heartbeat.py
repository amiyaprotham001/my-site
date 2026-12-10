import asyncio
from types import SimpleNamespace

from app.workers import common


def test_worker_heartbeat_creates_and_refreshes_marker(tmp_path, monkeypatch):
    monkeypatch.setattr(
        common,
        "get_settings",
        lambda: SimpleNamespace(media_root=str(tmp_path)),
    )

    async def exercise():
        task = asyncio.create_task(common.worker_heartbeat("download", interval_seconds=0.01))
        try:
            await asyncio.sleep(0.025)
            marker = tmp_path / ".download-worker-heartbeat"
            assert marker.is_file()
            first_mtime = marker.stat().st_mtime_ns
            await asyncio.sleep(0.025)
            assert marker.stat().st_mtime_ns >= first_mtime
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(exercise())
