# Upgrade runbook

Applies to the self-hosted fork (docker compose). Plan 15 minutes of downtime for a normal release.

## Before

1. Read the release notes and `git log --oneline <deployed>..<new>`; note new migrations
   (`git diff <deployed>..<new> -- apps/api/migrations_lockfile.txt`).
2. Take a backup: `docker compose exec -T plane-db pg_dump -U plane -Fc plane > pre-upgrade-$(date +%F).dump`
   and confirm the WAL archive is advancing (`ls -t /srv/plane-backups/wal | head -3`). See `backup.md`.
3. Announce a maintenance window. Note the currently deployed image tags / git SHA for rollback.

## Upgrade

```
git fetch && git checkout <new tag or sha>
docker compose build api web admin space live    # builds the images, picks up new Python packages (e.g. ldap3)
docker compose stop worker beat-worker api web admin space live
docker compose run --rm migrator                  # runs migrations and `configure_instance` (adds new settings keys)
docker compose up -d
```

## Verify

- `docker compose ps` shows everything Up; `curl -sI https://<host>/api/instances/` returns 200 with the security headers.
- Sign in, open a board, create and delete a test item; check Settings > Audit log shows the sign-in.
- Celery: `docker compose logs --tail 50 worker beat-worker` has no tracebacks.

## Roll back

Migrations here are additive. If the new release misbehaves and migrations were applied:

1. `docker compose stop api worker beat-worker web admin space live`
2. Restore the pre-upgrade dump (`backup.md` section 4) or do a point-in-time restore to the minute before the upgrade.
3. `git checkout <previous sha>`, `docker compose build`, `docker compose up -d`.

If no migration ran, only step 3 is needed.

## Notes

- Optional features that need extra Python packages (LDAP needs `ldap3`: `pip install '.[sso]'`, built into the image
  when the image is rebuilt) stay disabled until the package is present.
- Dev only: `docker-compose-local.yml` includes Mailpit on http://localhost:8025 and routes all mail to it.
