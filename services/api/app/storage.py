from pathlib import Path
from uuid import UUID


_JOB_EXTENSIONS = ("mp4", "webm", "mkv", "mp3", "m4a", "wav", "flac", "opus", "ogg")


def remove_job_files(root: Path, job_id: UUID, output_path: str | None = None) -> None:
    root = root.resolve()
    names = {f"{job_id}.source", f"{job_id}.part"}
    names.update(f"{job_id}.{extension}" for extension in _JOB_EXTENSIONS)
    if output_path and Path(output_path).name == output_path:
        names.add(output_path)

    for name in names:
        path = (root / name).resolve()
        if path.parent == root:
            path.unlink(missing_ok=True)
