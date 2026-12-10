import asyncio
import pytest
from types import SimpleNamespace
from fastapi import HTTPException
from pydantic import ValidationError
from uuid import uuid4

from app.providers import detected_provider, provider_catalog, validate_direct_url
from app.schemas import CreateJob
from app.workers import download
from app.workers.download import DownloadError, media_extension


def test_direct_media_requires_https_and_exact_admin_allowlist():
    assert validate_direct_url(
        "https://media.example.test/video.mp4",
        frozenset({"media.example.test"}),
    ) == "media.example.test"
    for url in (
        "http://media.example.test/video.mp4",
        "https://user@media.example.test/video.mp4",
        "https://127.0.0.1/video.mp4",
        "https://media.example.test:8443/video.mp4",
        "https://not-allowlisted.example.test/video.mp4",
    ):
        with pytest.raises(HTTPException):
            validate_direct_url(url, frozenset({"media.example.test"}))


def test_social_platforms_never_become_downloadable_from_allowlist():
    with pytest.raises(HTTPException) as error:
        validate_direct_url("https://www.youtube.com/watch?v=example", frozenset({"www.youtube.com"}))
    assert error.value.status_code == 403
    assert detected_provider("www.youtube.com") == "OFFICIAL_EXPORT_ONLY"
    assert {item["policy"] for item in provider_catalog() if item["name"] == "Instagram"} == {"DISABLED"}


def test_download_worker_rechecks_url_policy(monkeypatch):
    monkeypatch.setattr(
        download,
        "get_settings",
        lambda: SimpleNamespace(direct_hosts=frozenset({"media.example.test"})),
    )
    assert download.checked_url("https://media.example.test/file.mp4")[0] == "media.example.test"
    with pytest.raises(DownloadError):
        download.checked_url("http://media.example.test/file.mp4")
    with pytest.raises(DownloadError):
        download.checked_url("https://10.0.0.1/file.mp4")
    with pytest.raises(DownloadError):
        download.checked_url("https://other.example.test/file.mp4")


def test_redirect_destination_is_rechecked_against_allowlist(monkeypatch):
    monkeypatch.setattr(
        download,
        "get_settings",
        lambda: SimpleNamespace(direct_hosts=frozenset({"media.example.test"})),
    )
    with pytest.raises(DownloadError):
        download.checked_url("https://untrusted.example.test/redirected.mp4")


def test_fetch_rejects_redirect_to_unallowlisted_host(monkeypatch, tmp_path):
    monkeypatch.setattr(
        download,
        "get_settings",
        lambda: SimpleNamespace(
            direct_hosts=frozenset({"media.example.test"}),
            max_download_bytes=1024,
        ),
    )
    requested_urls = []

    class RedirectResponse:
        status = 302
        headers = {"Location": "https://untrusted.example.test/video.mp4"}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

    class ClientSession:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        def get(self, url, **_kwargs):
            requested_urls.append(url)
            return RedirectResponse()

    monkeypatch.setattr(download.aiohttp, "ClientSession", ClientSession)
    with pytest.raises(DownloadError, match="source_rejected"):
        asyncio.run(
            download.fetch_media(
                uuid4(),
                "https://media.example.test/start.mp4",
                tmp_path / "download.part",
            )
        )
    assert requested_urls == ["https://media.example.test/start.mp4"]


def test_output_format_cannot_inject_shell_arguments():
    with pytest.raises(ValidationError):
        CreateJob(
            url="https://media.example.test/video.mp4",
            output_format="mp4; touch /tmp/should-not-exist",
            authorized=True,
        )


@pytest.mark.parametrize(
    ("prefix", "extension"),
    [
        (b"\x00\x00\x00\x18ftypisom", "mp4"),
        (b"\x00\x00\x00\x18ftypM4A ", "m4a"),
        (b"\x1a\x45\xdf\xa3\x93", "webm"),
        (b"ID3\x04\x00\x00", "mp3"),
        (b"fLaC\x00\x00\x00\x22", "flac"),
        (b"RIFF\x00\x00\x00\x00WAVE", "wav"),
    ],
)
def test_download_accepts_only_recognized_media_signatures(prefix, extension):
    assert media_extension(prefix) == extension


def test_download_rejects_html_and_unknown_content():
    with pytest.raises(DownloadError, match="unsupported_media"):
        media_extension(b"<!doctype html><html>")
