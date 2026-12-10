import ipaddress
from urllib.parse import urlsplit

from fastapi import HTTPException

SOCIAL_POLICIES = {
    "youtube.com": "OFFICIAL_EXPORT_ONLY",
    "youtu.be": "OFFICIAL_EXPORT_ONLY",
    "instagram.com": "DISABLED",
    "tiktok.com": "DISABLED",
    "facebook.com": "DISABLED",
}


def detected_provider(host: str) -> str | None:
    normalized = host.lower().rstrip(".")
    for domain, policy in SOCIAL_POLICIES.items():
        if normalized == domain or normalized.endswith(f".{domain}"):
            return policy
    return None


def validate_direct_url(url: str, allowed_hosts: frozenset[str]) -> str:
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower().rstrip(".")
        port = parsed.port
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid URL") from exc

    if parsed.scheme != "https" or not host or parsed.username or parsed.password:
        raise HTTPException(status_code=422, detail="Only public HTTPS media URLs are accepted")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise HTTPException(status_code=422, detail="IP address URLs are not accepted")
    if port not in (None, 443):
        raise HTTPException(status_code=422, detail="Non-standard ports are not allowed")
    if detected_provider(host):
        raise HTTPException(
            status_code=403,
            detail="This provider is not enabled for downloading. Use its official export workflow.",
        )
    if host not in allowed_hosts:
        raise HTTPException(status_code=403, detail="This source host is not configured by the administrator")
    return host


def provider_catalog() -> list[dict[str, str]]:
    return [
        {"name": "Direct media URL", "policy": "ENABLED_BY_ADMIN_HOST_ALLOWLIST"},
        {"name": "YouTube", "policy": "OFFICIAL_EXPORT_ONLY"},
        {"name": "Instagram", "policy": "DISABLED"},
        {"name": "TikTok", "policy": "DISABLED"},
        {"name": "Facebook", "policy": "DISABLED"},
    ]
