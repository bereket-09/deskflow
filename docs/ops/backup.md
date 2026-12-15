# Backups and point-in-time restore (Postgres)

Plane keeps everything that matters in Postgres (work items, comments, audit log) plus uploaded files in the
object store (MinIO / S3). Back up both.

## 1. Continuous WAL archiving

In the Postgres container (compose service `plane-db`, image `postgres:15.7-alpine`) enable archiving. Mount a
volume `/backups` (a different disk or host than `pgdata`) and set:

```
# postgresql.conf (or `command: postgres -c ...` in compose)
wal_level = replica
archive_mode = on
archive_command = 'test ! -f /backups/wal/%f && cp %p /backups/wal/%f'
archive_timeout = 300        # force a segment at least every 5 minutes => RPO about 5 min
```

Compose snippet for production:

```yaml
plane-db:
  command: >
    postgres -c wal_level=replica -c archive_mode=on
    -c "archive_command=test ! -f /backups/wal/%f && cp %p /backups/wal/%f" -c archive_timeout=300
  volumes:
    - pgdata:/var/lib/postgresql/data
    - /srv/plane-backups:/backups
```

Create `/srv/plane-backups/wal` owned by the postgres user (uid 70 on alpine) before the first start. For S3, replace
`cp` with `wal-g wal-push %p` or `pgbackrest archive-push %p` (both are drop-in); the rest of this runbook is unchanged.

## 2. Base backup (daily)

`docs/ops/scripts/pg_backup.sh` takes a base backup with `pg_basebackup`, keeps 7 daily copies and removes WAL older than
the oldest kept base. Run it from cron on the Docker host:

```
15 2 * * *  /opt/plane/docs/ops/scripts/pg_backup.sh >> /var/log/plane-backup.log 2>&1
```

It also dumps the MinIO bucket with `mc mirror` when `MINIO_ALIAS` is set (see the script header).

Always test: once a month run the restore drill below into a scratch container and open the result.

## 3. Restore to a point in time

Example: someone deleted a project at 14:03, restore to 14:02.

1. Stop writers: `docker compose stop api worker beat-worker live`.
2. Keep the damaged data: `docker compose stop plane-db && mv <pgdata volume dir> <pgdata>.broken`.
3. Restore the newest base backup taken before the target time into an empty data dir:
   `tar -xzf /srv/plane-backups/base/<date>/base.tar.gz -C <new pgdata>` (and `pg_wal.tar.gz` into `pg_wal/`).
4. Tell Postgres how to replay:
   ```
   # in <new pgdata>/postgresql.auto.conf
   restore_command = 'cp /backups/wal/%f %p'
   recovery_target_time = '2026-12-04 14:02:00+00'
   recovery_target_action = 'promote'
   ```
   `touch <new pgdata>/recovery.signal`
5. Start `plane-db`. Watch the log for `recovery stopping before commit` then `database system is ready`.
6. Check the data (`select count(*) from issues;`, open the project), then start the other services.
7. If the result is wrong, repeat from step 3 with another target time. Recovery is repeatable as long as the WAL
   archive is intact.

Remember: restoring rewinds everything after the target (new comments, new items). Export what you need first.

## 4. Simple logical dump (small installs, before upgrades)

```
docker compose exec -T plane-db pg_dump -U plane -Fc plane > plane-$(date +%F).dump
docker compose exec -T plane-db pg_restore -U plane -d plane --clean --if-exists < plane-2026-12-04.dump
```

## 5. What is not covered

- Redis/Valkey holds only caches and queues; no backup needed.
- RabbitMQ: queued jobs are lost on disk loss; periodic tasks are re-created by beat.
- Secrets (`apps/api/.env`, `SECRET_KEY`): store in your password manager. Encrypted instance settings (OIDC client
  secret, SMTP password) cannot be read without the same `SECRET_KEY`.
