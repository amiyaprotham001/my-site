FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10
WORKDIR /app
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
COPY services/api/pyproject.toml .
COPY services/api/requirements.lock .
COPY services/api/app ./app
RUN pip install --no-cache-dir "setuptools==80.9.0" "jaraco.context==6.1.0" "wheel==0.46.2" \
    && pip install --no-cache-dir --require-hashes -r requirements.lock \
    && pip install --no-cache-dir --no-deps --no-build-isolation .
COPY services/api/alembic.ini ./alembic.ini
COPY services/api/migrations ./migrations
RUN groupadd --system --gid 2000 media \
    && useradd --system --uid 10001 --gid 2000 --create-home appuser \
    && mkdir -p /media && chown 10001:2000 /media && chmod 2770 /media
USER 10001:2000
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
