FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY services/api/pyproject.toml .
COPY services/api/requirements.lock .
COPY services/api/app ./app
RUN pip install --no-cache-dir "setuptools==84.2.1" "jaraco.context==6.1.0" "wheel==0.46.2" \
    && pip install --no-cache-dir --require-hashes -r requirements.lock \
    && pip install --no-cache-dir --no-deps --no-build-isolation .
RUN groupadd --system --gid 2000 media \
    && useradd --system --uid 10003 --gid 2000 --create-home converter \
    && mkdir -p /media && chown 10003:2000 /media && chmod 2770 /media
USER 10003:2000
CMD ["python", "-m", "app.workers.convert"]
