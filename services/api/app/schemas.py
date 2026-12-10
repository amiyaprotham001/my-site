from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

OutputFormat = Literal[
    "original",
    "mp4",
    "webm",
    "mkv",
    "mp3",
    "m4a",
    "wav",
    "flac",
    "opus",
    "srt",
    "vtt",
    "subtitle_srt",
    "subtitle_vtt",
    "thumb_jpg",
    "thumb_png",
]


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    invite_code: str | None = None
    totp_code: str | None = Field(default=None, pattern=r"^\d{6}$")


class UserView(BaseModel):
    id: UUID
    email: EmailStr
    is_admin: bool
    model_config = ConfigDict(from_attributes=True)


class AdminUserView(UserView):
    suspended: bool
    daily_job_limit: int
    storage_quota_bytes: int
    created_at: datetime


class AdminUserUpdate(BaseModel):
    suspended: bool | None = None
    daily_job_limit: int | None = Field(default=None, ge=1, le=10_000)
    storage_quota_bytes: int | None = Field(default=None, ge=1, le=1_099_511_627_776)


class AdminAuditLogView(BaseModel):
    id: UUID
    actor_id: UUID | None
    action: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CreateJob(BaseModel):
    url: str = Field(min_length=10, max_length=2048)
    output_format: OutputFormat = "original"
    authorized: bool


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=12, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class TotpCode(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class JobView(BaseModel):
    id: UUID
    provider: str
    output_format: str
    status: str
    progress: float
    output_bytes: int | None
    error_code: str | None
    file_expires_at: datetime | None
    file_expired: bool
    created_at: datetime
    completed_at: datetime | None

    model_config = ConfigDict(from_attributes=True)
