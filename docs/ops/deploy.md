# Production deployment notes

## docker compose (supported path)

`docker-compose.yml` + `apps/proxy/Caddyfile.ce` is the production layout: Caddy terminates TLS (automatic certificates),
proxies `/api`, `/auth`, `/static` to the API, `/god-mode` to admin, everything else to web.

Checklist before going live:

- `apps/api/.env`: set a real `SECRET_KEY` (the API refuses the example keys), `DEBUG=0`, `WEB_URL`, `CORS_ALLOWED_ORIGINS`
  with `https://` origins. With https URLs the session and CSRF cookies are `Secure` and HSTS (1 year) is sent
  automatically; set `SECURE_HSTS_SECONDS=0` to turn HSTS off.
- `NUM_PROXIES=1` so rate limits see the real client IP behind Caddy. Rate limits: sign-in
  `AUTHENTICATION_RATE_LIMIT` (default 10/minute/IP), anonymous API `API_ANON_RATE_LIMIT` (30/minute), signed-in users
  `API_USER_RATE_LIMIT` (1500/minute), API keys `API_KEY_RATE_LIMIT` (60/minute).
- Email: set SMTP in god-mode (Email). Do not point production at Mailpit (the Mailpit env vars exist only in
  `docker-compose-local.yml`).
- Postgres WAL archiving and the daily base backup (`backup.md`). Put `/backups` on another disk.
- Postgres/Redis/RabbitMQ/MinIO ports must not be published to the internet (only 80/443 on Caddy).
- Do not seed or load-test against production data; use `tools/loadtest/README.md` on a copy.

## Helm / Kubernetes (skeleton, not built yet)

Map the compose services one to one:

| Compose service | Kubernetes object | Notes |
| --- | --- | --- |
| api, worker, beat-worker, migrator | Deployment x3 + Job (pre-upgrade hook) | same image, different `command`; beat must run with exactly 1 replica |
| web, admin, space, live | Deployment each | stateless |
| plane-db | managed Postgres (recommended) or CloudNativePG | enable WAL archiving to object storage; see `backup.md` |
| plane-redis, plane-mq | StatefulSet or managed | cache and queue only |
| plane-minio | S3 bucket | set `USE_MINIO=0` and the AWS_* variables |
| Caddy | Ingress (nginx/traefik) + cert-manager | route table is in `apps/proxy/Caddyfile.ce`; add the security headers from there |

Chart layout when it is needed: `deploy/helm/plane/{Chart.yaml,values.yaml,templates/}` with one `values.yaml` block per
service (image, replicas, env, resources) and a shared `Secret` for `apps/api/.env`. Run migrations as a Helm
`pre-upgrade` hook Job (`./bin/docker-entrypoint-migrator.sh`).
