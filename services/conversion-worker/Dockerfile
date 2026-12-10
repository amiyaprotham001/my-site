FROM python:3.12.16-alpine3.25@sha256:cc41743f6d37490ec4012f2c06922788bd2bf741ed16822f8f98536ba5a8d030
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10
WORKDIR /app

# FFmpeg and the runtime shared libraries remain; native build tooling is removed.
RUN apk upgrade --no-cache \
    && apk add --no-cache ffmpeg libffi openssl libstdc++ \
    && apk add --no-cache --virtual .build-deps build-base cargo libffi-dev openssl-dev linux-headers

COPY services/api/pyproject.toml .
COPY services/api/requirements.lock .
COPY services/api/app ./app
RUN pip install --no-cache-dir "setuptools==84.2.1" "jaraco.context==6.1.0" "wheel==0.46.2" \
    && pip install --no-cache-dir --require-hashes -r requirements.lock \
    && pip install --no-cache-dir --no-deps --no-build-isolation . \
    && apk del .build-deps

RUN addgroup -S -g 2000 media \
    && adduser -S -D -u 10003 -G media converter \
    && mkdir -p /media \
    && chown 10003:2000 /media \
    && chmod 2770 /media

USER 10003:2000
CMD ["python", "-m", "app.workers.convert"]
