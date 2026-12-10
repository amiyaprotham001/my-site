FROM alpine:3.25@sha256:69447917796609cfd4bc55d0e4989e311549510ca3c5ee4eb768e25dce5f78bc
RUN apk add --no-cache \
    age=1.4.0-r0 \
    postgresql17-client=17.12-r1 \
    py3-boto3=1.43.91-r0
COPY backup-loop.sh /usr/local/bin/backup-loop
COPY offsite-upload.py /usr/local/bin/offsite-upload.py
RUN chmod 0555 /usr/local/bin/backup-loop /usr/local/bin/offsite-upload.py \
    && mkdir -p /backups \
    && chown postgres:postgres /backups
USER postgres
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENTRYPOINT ["/usr/local/bin/backup-loop"]
