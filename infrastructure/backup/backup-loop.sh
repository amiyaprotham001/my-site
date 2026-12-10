#!/bin/sh
set -eu

interval="${BACKUP_INTERVAL_SECONDS:-86400}"
retention_days="${BACKUP_RETENTION_DAYS:-14}"
offsite_required="${BACKUP_REQUIRE_OFFSITE:-false}"
bucket="${BACKUP_S3_BUCKET:-}"
recipient="${BACKUP_AGE_RECIPIENT:-}"
umask 077

if [ "$offsite_required" = "true" ] && [ -z "$bucket" ]; then
  echo "BACKUP_S3_BUCKET is required when BACKUP_REQUIRE_OFFSITE=true" >&2
  exit 1
fi
if [ -n "$bucket" ] && [ -z "$recipient" ]; then
  echo "BACKUP_AGE_RECIPIENT is required for off-site backups" >&2
  exit 1
fi

mkdir -p /backups

while true; do
  timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
  raw_dump="/backups/.open-media-hub-${timestamp}.dump"
  if [ -n "$recipient" ]; then
    destination="/backups/open-media-hub-${timestamp}.dump.age"
  else
    destination="/backups/open-media-hub-${timestamp}.dump"
  fi
  temporary="${destination}.partial"
  cleanup() {
    rm -f "$raw_dump" "$temporary"
  }
  trap cleanup EXIT HUP INT TERM

  pg_dump --format=custom --no-owner --no-acl --file="$raw_dump" --dbname="$PGDATABASE"
  pg_restore --list "$raw_dump" >/dev/null
  if [ -n "$recipient" ]; then
    age --recipient "$recipient" --output "$temporary" "$raw_dump"
  else
    mv "$raw_dump" "$temporary"
  fi
  mv "$temporary" "$destination"
  rm -f "$raw_dump"

  if [ -n "$bucket" ]; then
    python3 /usr/local/bin/offsite-upload.py "$destination"
  fi

  touch /backups/.last-success
  find /backups -type f -name 'open-media-hub-*.dump*' -mtime "+${retention_days}" -delete
  echo "Database backup completed: ${timestamp}"
  trap - EXIT HUP INT TERM
  sleep "$interval"
done
