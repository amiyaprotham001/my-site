from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.middleware import RequestBodyLimitMiddleware
from app.settings import get_settings


def test_chunked_upload_body_limit_is_enforced(monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "16")
    get_settings.cache_clear()
    app = FastAPI()
    app.add_middleware(RequestBodyLimitMiddleware)

    @app.post("/api/v1/uploads")
    async def consume_upload(request: Request):
        return {"bytes": len(await request.body())}

    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/uploads",
                content=iter([b"a" * 40_000, b"b" * 40_000]),
            )
        assert response.status_code == 413
    finally:
        get_settings.cache_clear()
