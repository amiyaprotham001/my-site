# Database Backup and Recovery

The `db-backup` service creates PostgreSQL custom-format dumps in the `backups` Docker volume. With `BACKUP_AGE_RECIPIENT` configured, the dump is encrypted using `age` before it is retained locally or uploaded. For public deployment, set `BACKUP_REQUIRE_OFFSITE=true`, configure an S3-compatible bucket, and keep the age identity private key on a separate, access-controlled recovery device.

## Configure encrypted off-site backups

On a trusted workstation that is not the application VPS, create and protect an age identity:

```sh
age-keygen -o /secure/offline/omh-backup-identity.txt
age-keygen -y /secure/offline/omh-backup-identity.txt
```

Set the displayed public recipient in `.env` as `BACKUP_AGE_RECIPIENT`. Never copy the private identity file to the VPS or repository. Configure `BACKUP_S3_BUCKET`, an optional `BACKUP_S3_PREFIX`, and an IAM access key limited to `s3:PutObject` and `s3:GetObject` for that bucket/prefix. Use an HTTPS endpoint if using S3-compatible storage. Keep AWS credentials in the ignored `.env` file or inject them through a protected deployment secret mechanism.

Set `BACKUP_REQUIRE_OFFSITE=true` so the backup service refuses to run unless off-site storage and the age recipient are configured. The service validates each database dump with `pg_restore --list`, uploads only `.age` files, then checks the remote object size, metadata checksum, and read-back SHA-256. Configure bucket lifecycle/retention separately; local retention is controlled by `BACKUP_RETENTION_DAYS`.

## Verify and decrypt a backup

List local backups:

```sh
docker compose exec db-backup ls -l /backups
```

For encrypted off-site backups, download the `.dump.age` object to the trusted recovery workstation, then decrypt and validate it:

```sh
age --decrypt --identity /secure/offline/omh-backup-identity.txt \
  --output open-media-hub.dump open-media-hub-<timestamp>.dump.age
pg_restore --list open-media-hub.dump >/dev/null
sha256sum open-media-hub.dump
```

The private identity must remain offline and must not be sent to a container or copied into the application environment. Retain old identities while backups encrypted to their recipients are still within the recovery retention period.

## Restore into a separate database

Perform recovery drills in an isolated environment. In a disposable or designated recovery stack, create a new database and restore the decrypted dump into it:

```sh
docker compose exec db createdb -U open_media_hub open_media_hub_restore
docker compose exec -T db pg_restore --no-owner --no-acl \
  --dbname=open_media_hub_restore - < open-media-hub.dump
docker compose exec db psql -U open_media_hub -d open_media_hub_restore \
  -c 'SELECT version_num FROM alembic_version;'
```

Verify expected users/jobs and run application checks against the restored database before promoting it. Never drop or overwrite the production database as part of a restore drill. Record the restore duration and the exact backup object used.
