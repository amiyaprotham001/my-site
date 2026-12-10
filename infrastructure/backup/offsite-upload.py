#!/usr/bin/env python3
import hashlib
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

import boto3


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: offsite-upload.py ENCRYPTED_BACKUP")

    backup = Path(sys.argv[1])
    bucket = os.environ["BACKUP_S3_BUCKET"]
    prefix = os.environ.get("BACKUP_S3_PREFIX", "open-media-hub").strip("/")
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
    endpoint = os.environ.get("BACKUP_S3_ENDPOINT_URL") or None
    if backup.suffix != ".age" or not backup.is_file():
        raise ValueError("off-site backup must be an existing age-encrypted file")
    if endpoint and urlsplit(endpoint).scheme != "https":
        raise ValueError("off-site storage endpoints must use HTTPS")

    checksum = hashlib.sha256()
    with backup.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            checksum.update(chunk)
    digest = checksum.hexdigest()
    key = f"{prefix}/{backup.name}" if prefix else backup.name
    client = boto3.client("s3", region_name=region, endpoint_url=endpoint)
    client.upload_file(
        str(backup),
        bucket,
        key,
        ExtraArgs={"Metadata": {"sha256": digest, "encryption": "age"}},
    )
    remote = client.head_object(Bucket=bucket, Key=key)
    if remote["ContentLength"] != backup.stat().st_size:
        raise RuntimeError("off-site backup size verification failed")
    if remote.get("Metadata", {}).get("sha256") != digest:
        raise RuntimeError("off-site backup checksum verification failed")
    downloaded = client.get_object(Bucket=bucket, Key=key)
    remote_checksum = hashlib.sha256()
    remote_size = 0
    try:
        while chunk := downloaded["Body"].read(1024 * 1024):
            remote_checksum.update(chunk)
            remote_size += len(chunk)
    finally:
        downloaded["Body"].close()
    if remote_size != backup.stat().st_size or remote_checksum.hexdigest() != digest:
        raise RuntimeError("off-site backup read-back verification failed")
    print(f"Verified off-site backup object: s3://{bucket}/{key}")


if __name__ == "__main__":
    main()
