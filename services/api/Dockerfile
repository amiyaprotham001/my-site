FROM python:3.12.16-alpine3.25@sha256:cc41743f6d37490ec4012f2c06922788bd2bf741ed16822f8f98536ba5a8d030
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10
WORKDIR /app

# Keep only the runtime libraries in the final image. Build native Python wheels
# against the same Alpine/musl base, then remove compiler and Rust toolchains.
RUN apk upgrade --no-cache \
    && apk add --no-cache libffi openssl libstdc++ \
    && apk add --no-cache --virtual .build-deps build-base cargo libffi-dev openssl-dev linux-headers \
    && pip install --no-cache-dir "setuptools==84.2.1" "jaraco.context==6.1.0" "wheel==0.46.2" \
    && true

COPY services/api/pyproject.toml .
COPY services/api/requirements.lock .
COPY services/api/app ./app
RUN pip install --no-cache-dir --require-hashes -r requirements.lock \
    && pip install --no-cache-dir --no-deps --no-build-isolation . \
    && apk del .build-deps

COPY services/api/alembic.ini ./alembic.ini
COPY services/api/migrations ./migrations
RUN addgroup -S -g 2000 media \
    && adduser -S -D -u 10001 -G media appuser \
    && mkdir -p /media \
    && chown 10001:2000 /media \
    && chmod 2770 /media

USER 10001:2000
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
