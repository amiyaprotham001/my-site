from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    public_origin: str = "http://localhost"
    cookie_secure: bool = False
    session_ttl_hours: int = 24
    invite_code: str = ""
    totp_encryption_key: str = ""
    direct_media_hosts: str = ""
    max_download_bytes: int = 524_288_000
    max_upload_bytes: int = 524_288_000
    max_request_body_bytes: int = 1_048_576
    max_active_jobs_per_user: int = 2
    daily_jobs_per_user: int = 20
    job_timeout_seconds: int = 900
    media_retention_hours: int = 2
    media_root: str = "/media"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def direct_hosts(self) -> frozenset[str]:
        return frozenset(
            host.strip().lower().rstrip(".")
            for host in self.direct_media_hosts.split(",")
            if host.strip()
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
