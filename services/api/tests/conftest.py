import os

os.environ.setdefault(
    "DATABASE_URL",
    "sqlite+aiosqlite:////tmp/omh-api-tests-unused.sqlite3",
)
os.environ.setdefault("DIRECT_MEDIA_HOSTS", "media.example.test")
os.environ.setdefault("INVITE_CODE", "test-invite-code")
os.environ.setdefault("PUBLIC_ORIGIN", "http://testserver")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("MEDIA_ROOT", "/tmp/omh-api-tests-media")
os.environ.setdefault(
    "TOTP_ENCRYPTION_KEY",
    "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
)
